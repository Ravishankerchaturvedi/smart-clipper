import json
import shutil
import subprocess

import pytest

from smart_clipper import core

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for integration tests",
)


def _make_video(path, seconds=1.5, audio=True):
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100"]
    cmd += ["-t", str(seconds)]
    if audio:
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    cmd += [str(path), "-y"]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


def test_probe_reports_dimensions_audio_and_duration(tmp_path):
    video = _make_video(tmp_path / "v.mp4")
    info = core.probe(video)
    assert (info["width"], info["height"]) == (320, 180)
    assert info["has_audio"] is True
    assert 1.0 <= info["duration"] <= 2.0


def test_run_plan_renders_tracked_and_centred_clips(tmp_path):
    video = _make_video(tmp_path / "source.mp4", seconds=2.0)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps({
        "source": "source.mp4",
        "aspect": "9:16",
        "size": 180,
        "moments": [
            {"label": "first cut", "start": 0.0, "end": 0.8},
            {"label": "second cut", "start": 0.8, "end": 1.6},
        ],
        "track": [
            {"t": 0.0, "cx": 0.2, "cy": 0.5, "found": True},
            {"t": 0.8, "cx": 0.8, "cy": 0.5, "found": True},
        ],
    }), encoding="utf-8")
    out_dir = tmp_path / "out"
    result = core.run_plan(plan_path, out_dir=out_dir)
    assert result["ok"] is True
    assert len(result["clips"]) == 2
    for clip in result["clips"]:
        assert (clip["width"], clip["height"]) == (180, 320)
        assert clip["mode"] == "subject"
        assert clip["samples_used"] == 2
        assert (out_dir / clip["path"].split("/")[-1]).is_file()
    # output files are real, readable video
    info = core.probe(result["clips"][0]["path"])
    assert (info["width"], info["height"]) == (180, 320)


def test_stitch_mixed_clips_and_mux_voiceover(tmp_path):
    first = _make_video(tmp_path / "a.mp4", seconds=0.8, audio=True)
    second = _make_video(tmp_path / "b.mp4", seconds=0.8, audio=False)
    stitched = tmp_path / "joined.mp4"
    s = core.stitch_videos([first, second], stitched, width=160, height=90, fps=24)
    assert s["ok"] is True
    assert (s["width"], s["height"]) == (160, 90)
    assert s["has_audio"] is True
    assert s["duration"] > 1.0

    voice = tmp_path / "voice.wav"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi",
        "-i", "sine=frequency=660:sample_rate=44100", "-t", "0.8", str(voice), "-y",
    ], check=True, capture_output=True)

    replaced = tmp_path / "replaced.mp4"
    r = core.mux_voiceover(stitched, voice, replaced, mode="replace")
    assert r["ok"] is True and r["mode"] == "replace" and r["has_audio"] is True

    ducked = tmp_path / "ducked.mp4"
    d = core.mux_voiceover(stitched, voice, ducked, mode="duck", duck_volume=0.2)
    assert d["ok"] is True and d["mode"] == "duck" and d["duck_volume"] == 0.2

    # ducking a silent video falls back to replace
    silent = _make_video(tmp_path / "silent.mp4", seconds=0.6, audio=False)
    fallback = tmp_path / "fallback.mp4"
    f = core.mux_voiceover(silent, voice, fallback, mode="duck")
    assert f["mode"] == "replace"
