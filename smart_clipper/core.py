"""Core video probe, crop planning, clipping, stitching and muxing."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence


class ToolError(Exception):
    """An input or processing error that should be shown without a traceback."""


def _even(n: float) -> int:
    value = int(math.floor(float(n) / 2.0) * 2)
    return max(2, value)


def _binary(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise ToolError(f"{name} not found on PATH; install ffmpeg to use smart-clipper")
    return found


def _run(cmd: Sequence[str], timeout: int = 600) -> str:
    try:
        proc = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"{Path(cmd[0]).name} timed out after {timeout}s") from exc
    except OSError as exc:
        raise ToolError(f"could not run {cmd[0]}: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        if len(detail) > 600:
            detail = detail[-600:]
        raise ToolError(f"{Path(cmd[0]).name} failed (rc={proc.returncode}): {detail}")
    return proc.stdout


def _require_file(path: str | Path, label: str) -> Path:
    p = Path(path)
    if not p.is_file():
        raise ToolError(f"{label} not found: {path}")
    return p


def probe(path: str | Path) -> dict[str, Any]:
    """Return width, height, duration, codec and audio presence for a video."""
    source = _require_file(path, "video")
    ffprobe = _binary("ffprobe")
    out = _run([
        ffprobe,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,codec_name:format=duration",
        "-of", "json",
        str(source),
    ], timeout=60)
    try:
        data = json.loads(out or "{}")
    except json.JSONDecodeError as exc:
        raise ToolError(f"could not read ffprobe output for {source}") from exc
    streams = data.get("streams") or []
    if not streams:
        raise ToolError(f"no video stream found in {source}")
    stream = streams[0]
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ToolError(f"could not read video dimensions for {source}")
    duration_raw = (data.get("format") or {}).get("duration")
    try:
        duration = round(float(duration_raw), 3)
    except (TypeError, ValueError):
        duration = 0.0

    audio_out = _run([
        ffprobe,
        "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=index",
        "-of", "csv=p=0",
        str(source),
    ], timeout=60)
    return {
        "width": width,
        "height": height,
        "duration": duration,
        "codec": stream.get("codec_name") or "",
        "has_audio": bool(audio_out.strip()),
    }


def parse_aspect(spec: str) -> tuple[int, int]:
    """Parse a ratio such as '9:16', '16:9' or '1:1'."""
    if not isinstance(spec, str) or not re.fullmatch(r"\s*\d+\s*:\s*\d+\s*", spec):
        raise ToolError(f"invalid aspect ratio: {spec!r} (expected W:H, e.g. 9:16)")
    left, right = spec.split(":", 1)
    aw, ah = int(left), int(right)
    if aw <= 0 or ah <= 0:
        raise ToolError(f"invalid aspect ratio: {spec!r} (both sides must be positive)")
    return aw, ah


def output_dimensions(aspect: str, size: int = 1080) -> tuple[int, int]:
    """Return output width and height for a target aspect and base size."""
    aw, ah = parse_aspect(aspect)
    if not isinstance(size, int) or isinstance(size, bool) or size < 16:
        raise ToolError("size must be an integer of at least 16")
    ratio = aw / ah
    if ratio < 1:
        return _even(size), _even(size / ratio)
    if ratio > 1:
        return _even(size * ratio), _even(size)
    return _even(size), _even(size)


def crop_geometry(src_w: int, src_h: int, aspect: str) -> dict[str, Any]:
    """Compute the largest crop of the requested aspect inside the source frame."""
    if src_w <= 0 or src_h <= 0:
        raise ToolError("source dimensions must be positive")
    aw, ah = parse_aspect(aspect)
    target = aw / ah
    source = src_w / src_h
    if target <= source:
        crop_h = _even(src_h)
        crop_w = min(_even(crop_h * target), _even(src_w))
        axis = "x"
        slack = src_w - crop_w
    else:
        crop_w = _even(src_w)
        crop_h = min(_even(crop_w / target), _even(src_h))
        axis = "y"
        slack = src_h - crop_h
    if slack < 2:
        axis = None
        slack = 0
    return {
        "crop_w": crop_w,
        "crop_h": crop_h,
        "axis": axis,
        "slack": max(0, int(slack)),
        "src_w": src_w,
        "src_h": src_h,
    }


def _coordinate(sample: dict[str, Any], axis: str) -> float:
    key = "cx" if axis == "x" else "cy"
    try:
        value = float(sample.get(key, 0.5))
    except (TypeError, ValueError) as exc:
        raise ToolError(f"track sample {key} must be a number") from exc
    if math.isnan(value):
        raise ToolError(f"track sample {key} must be a number")
    return max(0.0, min(1.0, value))


def _normalise_samples(samples: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for index, raw in enumerate(samples):
        if not isinstance(raw, dict):
            raise ToolError(f"track sample {index} must be an object")
        try:
            t = float(raw.get("t"))
        except (TypeError, ValueError) as exc:
            raise ToolError(f"track sample {index} needs a numeric t") from exc
        if math.isnan(t) or t < 0:
            raise ToolError(f"track sample {index} has an invalid t")
        found = raw.get("found", True)
        cleaned.append({
            "t": t,
            "cx": raw.get("cx", 0.5),
            "cy": raw.get("cy", 0.5),
            "found": bool(found),
        })
    cleaned.sort(key=lambda item: item["t"])
    return cleaned


def smooth_subject_path(
    samples: Sequence[dict[str, Any]],
    axis: str,
    src_len: int,
    crop_len: int,
    slack: int,
    smoothing_radius: int = 1,
    max_pan_fraction: float = 0.2,
) -> list[dict[str, float]]:
    """Turn subject centres into a clamped, smoothed crop-offset path."""
    if slack < 2 or axis not in ("x", "y"):
        return []
    sample_list = _normalise_samples(samples)
    if not any(sample.get("found", True) for sample in sample_list):
        return []

    center = slack / 2.0
    last_good = center
    raw: list[float] = []
    for sample in sample_list:
        if not sample.get("found", True):
            raw.append(last_good)
            continue
        coord = _coordinate(sample, axis)
        offset = coord * src_len - crop_len / 2.0
        last_good = max(0.0, min(float(slack), offset))
        raw.append(last_good)

    radius = max(0, int(smoothing_radius))
    smoothed: list[float] = []
    for index in range(len(raw)):
        left = max(0, index - radius)
        right = min(len(raw) - 1, index + radius)
        window = raw[left:right + 1]
        smoothed.append(sum(window) / len(window))

    max_step = max(1.0, min(float(slack), max(8.0, slack * max_pan_fraction)))
    path: list[float] = [smoothed[0]]
    for value in smoothed[1:]:
        previous = path[-1]
        delta = max(-max_step, min(max_step, value - previous))
        path.append(max(0.0, min(float(slack), previous + delta)))

    return [
        {"t": round(sample["t"], 4), "offset": round(offset, 3)}
        for sample, offset in zip(sample_list, path)
    ]


def _num(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text or "0"


def build_crop_expr(times: Sequence[float], offsets: Sequence[float], slack: int) -> str:
    """Build an ffmpeg crop-offset expression from time-aligned offsets."""
    if len(times) != len(offsets):
        raise ToolError("times and offsets must have the same length")
    if not times:
        return str(int(round(slack / 2.0)))
    rounded = [int(round(max(0.0, min(float(slack), float(v))))) for v in offsets]
    if len(rounded) == 1 or len(set(rounded)) == 1:
        return str(rounded[0])

    expr = str(rounded[-1])
    for index in range(len(rounded) - 2, -1, -1):
        t0, t1 = float(times[index]), float(times[index + 1])
        v0, v1 = rounded[index], rounded[index + 1]
        span = max(0.001, t1 - t0)
        seg = f"({v0}+({v1}-{v0})*(t-{_num(t0)})/{_num(span)})"
        expr = f"if(lt(t,{_num(t1)}),{seg},{expr})"
    return f"max(0,min({int(slack)},{expr}))"


def plan_reframe(
    meta: dict[str, Any],
    aspect: str,
    size: int = 1080,
    samples: Sequence[dict[str, Any]] | None = None,
    smoothing_radius: int = 1,
    max_pan_fraction: float = 0.2,
) -> dict[str, Any]:
    """Combine frame geometry, output size and an optional subject path."""
    geom = crop_geometry(int(meta["width"]), int(meta["height"]), aspect)
    out_w, out_h = output_dimensions(aspect, size)
    plan: dict[str, Any] = {
        "crop_w": geom["crop_w"],
        "crop_h": geom["crop_h"],
        "out_w": out_w,
        "out_h": out_h,
        "axis": geom["axis"],
        "slack": geom["slack"],
        "mode": "center",
        "x_expr": str(int((int(meta["width"]) - geom["crop_w"]) / 2)),
        "y_expr": str(int((int(meta["height"]) - geom["crop_h"]) / 2)),
        "samples_used": 0,
    }
    axis = geom["axis"]
    if axis and samples:
        src_len = int(meta["width"]) if axis == "x" else int(meta["height"])
        crop_len = geom["crop_w"] if axis == "x" else geom["crop_h"]
        path = smooth_subject_path(
            samples,
            axis,
            src_len,
            crop_len,
            geom["slack"],
            smoothing_radius=smoothing_radius,
            max_pan_fraction=max_pan_fraction,
        )
        if path:
            times = [item["t"] for item in path]
            offsets = [item["offset"] for item in path]
            expr = build_crop_expr(times, offsets, geom["slack"])
            if axis == "x":
                plan["x_expr"] = expr
            else:
                plan["y_expr"] = expr
            plan["mode"] = "subject"
            plan["samples_used"] = len(path)
    return plan


def _filter_expr(plan: dict[str, Any]) -> str:
    return (
        f"[0:v]crop=w={plan['crop_w']}:h={plan['crop_h']}:"
        f"x='{plan['x_expr']}':y='{plan['y_expr']}',"
        f"scale={plan['out_w']}:{plan['out_h']}:flags=bicubic,setsar=1[vout]"
    )


def clip_video(
    source: str | Path,
    start: float,
    end: float,
    out_path: str | Path,
    aspect: str = "9:16",
    size: int = 1080,
    samples: Sequence[dict[str, Any]] | None = None,
    smoothing_radius: int = 1,
    max_pan_fraction: float = 0.2,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render one reframed clip and return its metadata."""
    src = _require_file(source, "video")
    info = meta or probe(src)
    try:
        start_f = float(start)
        end_f = float(end)
    except (TypeError, ValueError) as exc:
        raise ToolError("moment start and end must be numbers") from exc
    if start_f < 0:
        raise ToolError("moment start must be zero or greater")
    duration = float(info.get("duration") or 0.0)
    if duration > 0:
        end_f = min(end_f, duration)
    if end_f <= start_f:
        raise ToolError(f"moment is empty or outside the video: {start_f}..{end_f}")

    plan = plan_reframe(
        info, aspect, size, samples,
        smoothing_radius=smoothing_radius,
        max_pan_fraction=max_pan_fraction,
    )
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _binary("ffmpeg")
    _run([
        ffmpeg,
        "-v", "error",
        "-ss", _num(start_f),
        "-i", str(src),
        "-t", _num(end_f - start_f),
        "-filter_complex", _filter_expr(plan),
        "-map", "[vout]",
        "-map", "0:a?",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-movflags", "+faststart",
        str(target),
        "-y",
    ], timeout=600)
    if not target.is_file() or target.stat().st_size == 0:
        raise ToolError(f"ffmpeg did not write a clip to {target}")
    return {
        "path": str(target),
        "start": round(start_f, 3),
        "end": round(end_f, 3),
        "duration": round(end_f - start_f, 3),
        "aspect": aspect,
        "width": plan["out_w"],
        "height": plan["out_h"],
        "mode": plan["mode"],
        "crop": [plan["crop_w"], plan["crop_h"]],
        "samples_used": plan["samples_used"],
    }


def _slug(label: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(label or "").lower()).strip("-")
    return cleaned[:40] or fallback


def _load_samples(plan: dict[str, Any], base_dir: Path) -> list[dict[str, Any]]:
    raw = plan.get("track")
    if raw is None and plan.get("track_file"):
        track_path = Path(str(plan["track_file"]))
        if not track_path.is_absolute():
            track_path = base_dir / track_path
        try:
            loaded = json.loads(track_path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ToolError(f"track file not found: {track_path}") from exc
        except json.JSONDecodeError as exc:
            raise ToolError(f"track file is not valid JSON: {track_path}") from exc
        raw = loaded.get("samples") if isinstance(loaded, dict) else loaded
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ToolError("plan track must be a list of {t, cx, cy} samples")
    return raw


def _plan_params(plan: dict[str, Any]) -> tuple[str, int, float, float]:
    aspect = plan.get("aspect", "9:16")
    parse_aspect(aspect)
    size = plan.get("size", 1080)
    if not isinstance(size, int) or isinstance(size, bool):
        raise ToolError("plan size must be an integer")
    smoothing = plan.get("smoothing_radius", 1)
    if not isinstance(smoothing, int) or isinstance(smoothing, bool) or smoothing < 0:
        raise ToolError("plan smoothing_radius must be a non-negative integer")
    fraction = plan.get("max_pan_fraction", 0.2)
    try:
        fraction_f = float(fraction)
    except (TypeError, ValueError) as exc:
        raise ToolError("plan max_pan_fraction must be a number") from exc
    if not 0 < fraction_f <= 1:
        raise ToolError("plan max_pan_fraction must be between 0 and 1")
    return aspect, size, float(smoothing), fraction_f


def run_plan(
    plan_path: str | Path,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a clip plan JSON file and return a structured summary."""
    path = Path(plan_path)
    if not path.is_file():
        raise ToolError(f"plan not found: {plan_path}")
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ToolError(f"could not read plan: {plan_path}") from exc
    except json.JSONDecodeError as exc:
        raise ToolError(f"plan is not valid JSON: {plan_path}") from exc
    if not isinstance(plan, dict):
        raise ToolError("plan must be a JSON object")

    source_value = plan.get("source")
    if not isinstance(source_value, str) or not source_value.strip():
        raise ToolError("plan needs a source video path")
    source_path = Path(source_value)
    if not source_path.is_absolute():
        source_path = path.parent / source_path
    source_path = _require_file(source_path, "source video")

    moments = plan.get("moments")
    if not isinstance(moments, list) or not moments:
        raise ToolError("plan needs a non-empty moments list")
    aspect, size, smoothing, fraction = _plan_params(plan)
    samples = _load_samples(plan, path.parent)

    destination = Path(out_dir) if out_dir is not None else plan.get("output_dir")
    if destination is None:
        destination = path.parent / "clips"
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)

    meta = probe(source_path)
    clips: list[dict[str, Any]] = []
    for index, moment in enumerate(moments, start=1):
        if not isinstance(moment, dict):
            raise ToolError(f"moment {index} must be an object")
        label = str(moment.get("label") or f"clip {index}")
        slug = _slug(label, f"clip-{index:02d}")
        out_path = destination / f"clip-{index:02d}-{slug}.mp4"
        info = clip_video(
            source_path,
            moment.get("start"),
            moment.get("end"),
            out_path,
            aspect=aspect,
            size=size,
            samples=samples,
            smoothing_radius=int(smoothing),
            max_pan_fraction=fraction,
            meta=meta,
        )
        info["index"] = index
        info["label"] = label
        info["path"] = str(out_path)
        clips.append(info)

    return {
        "ok": True,
        "source": source_value,
        "source_meta": {
            "width": meta["width"],
            "height": meta["height"],
            "duration": meta["duration"],
            "has_audio": meta["has_audio"],
        },
        "aspect": aspect,
        "size": size,
        "output_dir": str(destination),
        "clips": clips,
    }


def stitch_videos(
    inputs: Sequence[str | Path],
    out_path: str | Path,
    width: int | None = None,
    height: int | None = None,
    fps: int = 30,
) -> dict[str, Any]:
    """Normalize several clips to one frame format, then concatenate them."""
    if not inputs:
        raise ToolError("stitch needs at least one input clip")
    if (width is None) != (height is None):
        raise ToolError("provide both width and height, or neither")
    if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
        raise ToolError("fps must be a positive integer")
    sources = [_require_file(item, "clip") for item in inputs]
    first = probe(sources[0])
    out_w = _even(width if width is not None else first["width"])
    out_h = _even(height if height is not None else first["height"])
    if out_w <= 0 or out_h <= 0:
        raise ToolError("output dimensions must be positive")

    ffmpeg = _binary("ffmpeg")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="smart-clipper-stitch-"))
    try:
        normalized: list[str] = []
        for index, source in enumerate(sources):
            segment = tmp / f"segment-{index:02d}.mp4"
            info = probe(source)
            vf = (
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
                f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2,"
                f"setsar=1,fps={fps},format=yuv420p"
            )
            common = [
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-ar", "44100", "-ac", "2",
            ]
            if info["has_audio"]:
                cmd = [ffmpeg, "-v", "error", "-i", str(source), "-vf", vf, *common, str(segment), "-y"]
            else:
                cmd = [
                    ffmpeg, "-v", "error",
                    "-i", str(source),
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-vf", vf,
                    "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                    *common, str(segment), "-y",
                ]
            _run(cmd, timeout=600)
            normalized.append(str(segment))

        concat_list = tmp / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{item.replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n" for item in normalized),
            encoding="utf-8",
        )
        _run([
            ffmpeg, "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", "-movflags", "+faststart",
            str(target), "-y",
        ], timeout=600)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if not target.is_file() or target.stat().st_size == 0:
        raise ToolError(f"stitch did not write {target}")
    result_meta = probe(target)
    return {
        "ok": True,
        "output": str(target),
        "inputs": len(sources),
        "width": result_meta["width"],
        "height": result_meta["height"],
        "duration": result_meta["duration"],
        "fps": fps,
        "has_audio": result_meta["has_audio"],
    }


def mux_voiceover(
    video: str | Path,
    audio: str | Path,
    out_path: str | Path,
    mode: str = "replace",
    duck_volume: float = 0.25,
) -> dict[str, Any]:
    """Replace the video audio with a voiceover, or duck the original under it."""
    if mode not in ("replace", "duck"):
        raise ToolError("mode must be 'replace' or 'duck'")
    try:
        volume = float(duck_volume)
    except (TypeError, ValueError) as exc:
        raise ToolError("duck_volume must be a number") from exc
    if not 0 <= volume <= 1:
        raise ToolError("duck_volume must be between 0 and 1")
    video_path = _require_file(video, "video")
    audio_path = _require_file(audio, "audio")
    info = probe(video_path)
    effective = "duck" if mode == "duck" and info["has_audio"] else "replace"

    ffmpeg = _binary("ffmpeg")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if effective == "duck":
        filter_complex = (
            f"[0:a]volume={volume}[bg];"
            "[bg][1:a]amix=inputs=2:duration=longest:dropout_transition=0[aout]"
        )
        cmd = [
            ffmpeg, "-v", "error",
            "-i", str(video_path), "-i", str(audio_path),
            "-filter_complex", filter_complex,
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart",
            str(target), "-y",
        ]
    else:
        cmd = [
            ffmpeg, "-v", "error",
            "-i", str(video_path), "-i", str(audio_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart",
            str(target), "-y",
        ]
    _run(cmd, timeout=600)
    if not target.is_file() or target.stat().st_size == 0:
        raise ToolError(f"mux did not write {target}")
    out_meta = probe(target)
    return {
        "ok": True,
        "output": str(target),
        "mode": effective,
        "requested_mode": mode,
        "duck_volume": volume if effective == "duck" else None,
        "width": out_meta["width"],
        "height": out_meta["height"],
        "duration": out_meta["duration"],
        "has_audio": out_meta["has_audio"],
    }
