"""Command line interface for smart-clipper."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Sequence

from . import core
from .core import ToolError


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="smart-clipper",
        description="Clip, smart-reframe, stitch and mux short-form video with ffmpeg and no API keys.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    probe_cmd = sub.add_parser("probe", help="inspect a video's dimensions, duration and audio")
    probe_cmd.add_argument("video", help="video file to inspect")
    probe_cmd.add_argument("--json", action="store_true", help="print one JSON object")

    clip_cmd = sub.add_parser("clip", help="render the moments listed in a clip plan JSON")
    clip_cmd.add_argument("plan", help="path to a clip plan JSON file")
    clip_cmd.add_argument("--out", default=None, help="directory for rendered clips")
    clip_cmd.add_argument("--json", action="store_true", help="print one JSON object")

    stitch_cmd = sub.add_parser("stitch", help="normalize and concatenate clips")
    stitch_cmd.add_argument("inputs", nargs="+", help="clip files in playback order")
    stitch_cmd.add_argument("--out", required=True, help="output video file")
    stitch_cmd.add_argument("--width", type=int, default=None, help="output width")
    stitch_cmd.add_argument("--height", type=int, default=None, help="output height")
    stitch_cmd.add_argument("--fps", type=int, default=30, help="output frame rate")
    stitch_cmd.add_argument("--json", action="store_true", help="print one JSON object")

    mux_cmd = sub.add_parser("mux", help="replace or duck video audio with a voiceover")
    mux_cmd.add_argument("video", help="video file")
    mux_cmd.add_argument("audio", help="voiceover audio file")
    mux_cmd.add_argument("--out", required=True, help="output video file")
    mux_cmd.add_argument("--mode", choices=["replace", "duck"], default="replace")
    mux_cmd.add_argument("--duck-volume", type=float, default=0.25)
    mux_cmd.add_argument("--json", action="store_true", help="print one JSON object")
    return parser


def _emit(payload: dict[str, Any], as_json: bool, lines: Sequence[str] | None = None) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for line in lines or []:
            print(line)


def _human(result: dict[str, Any], command: str) -> list[str]:
    if command == "probe":
        return [
            f"{result['width']}x{result['height']}  {result['duration']}s  "
            f"codec={result['codec']}  audio={'yes' if result['has_audio'] else 'no'}"
        ]
    if command == "clip":
        lines = [f"rendered {len(result['clips'])} clip(s) to {result['output_dir']}"]
        for clip in result["clips"]:
            lines.append(
                f"  {clip['index']:02d} {clip['label']}: {clip['width']}x{clip['height']} "
                f"{clip['duration']}s mode={clip['mode']} -> {clip['path']}"
            )
        return lines
    if command == "stitch":
        return [
            f"stitched {result['inputs']} clip(s) -> {result['output']} "
            f"({result['width']}x{result['height']}, {result['duration']}s)"
        ]
    if command == "mux":
        return [
            f"muxed ({result['mode']}) -> {result['output']} "
            f"({result['width']}x{result['height']}, {result['duration']}s)"
        ]
    return []


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "json", False))
    try:
        if args.command == "probe":
            result = {"ok": True, **core.probe(args.video)}
        elif args.command == "clip":
            result = core.run_plan(args.plan, out_dir=args.out)
        elif args.command == "stitch":
            result = core.stitch_videos(
                args.inputs, args.out,
                width=args.width, height=args.height, fps=args.fps,
            )
        elif args.command == "mux":
            result = core.mux_voiceover(
                args.video, args.audio, args.out,
                mode=args.mode, duck_volume=args.duck_volume,
            )
        else:
            raise ToolError(f"unknown command: {args.command}")
    except ToolError as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2
    _emit(result, as_json, _human(result, args.command))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
