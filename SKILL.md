---
name: smart-clipper
description: Turn long or wide video into short-form 9:16, 1:1 or 16:9 clips with optional subject-aware reframing, clip stitching and voiceover muxing using ffmpeg alone. Use when an agent needs to cut moments from a local video, reframe them for short form, join them, or replace/duck the soundtrack without paid APIs.
---

# smart-clipper

Run `smart-clipper clip plan.json --out DIR --json` to render the listed
moments to a target aspect, optionally following supplied subject-centre
samples with a smoothed, velocity-clamped crop path. `probe`, `stitch` and
`mux` cover inspection, joining and voiceover. The full skill procedure lives
at `skills/smart-clipper/SKILL.md`.
