"""Generic clip planning and ffmpeg rendering for short-form video."""

from .core import (
    ToolError,
    build_crop_expr,
    clip_video,
    crop_geometry,
    mux_voiceover,
    output_dimensions,
    parse_aspect,
    plan_reframe,
    probe,
    run_plan,
    smooth_subject_path,
    stitch_videos,
)

__version__ = "0.1.0"

__all__ = [
    "ToolError",
    "build_crop_expr",
    "clip_video",
    "crop_geometry",
    "mux_voiceover",
    "output_dimensions",
    "parse_aspect",
    "plan_reframe",
    "probe",
    "run_plan",
    "smooth_subject_path",
    "stitch_videos",
]
