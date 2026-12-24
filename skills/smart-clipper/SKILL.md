---
name: smart-clipper
description: Turn long or wide video into short-form 9:16, 1:1 or 16:9 clips with optional subject-aware reframing, clip stitching and voiceover muxing using ffmpeg alone. Use when an agent needs to cut moments from a local video, reframe them for short form, join them, or replace/duck the soundtrack without paid APIs.
---

# smart-clipper

Cut a local video into planned moments, reframe each clip to a target aspect
(9:16, 1:1 or 16:9) with an optional smoothed subject path, stitch clips of
mixed sizes together, and mux a voiceover on top. Everything runs with
ffmpeg; no network calls and no API keys.

## When to use it

Use this skill when you have a local video file and a list of moments to turn
into short-form clips. It is useful for repurposing long footage, making
vertical or square cuts from landscape sources, joining clips from different
cameras or codecs, and laying a voiceover over a silent or narrated edit.

Do not use it to download media, transcribe speech, generate video with a
model, or bypass a platform's terms. Subject tracking comes from the caller's
track samples; the tool never invents subject positions.

## Prerequisites

The CLI and ffmpeg must be installed:

```bash
pip install git+https://github.com/Ravishankerchaturvedi/smart-clipper
sudo apt-get install ffmpeg
```

## Procedure

1. Inspect the local video so you know its dimensions, duration and audio:

```bash
smart-clipper probe input.mp4 --json
```

2. Write a clip plan JSON. `source` is resolved relative to the plan file.
   Each moment has `start`, `end` and an optional `label`; `aspect` is `9:16`,
   `1:1` or `16:9`; `size` is the output base dimension (default 1080).
   Optional `track` samples are `{t, cx, cy, found}` with `t` in seconds from
   each clip's start and `cx`/`cy` normalised to 0..1.

3. Render the plan:

```bash
smart-clipper clip plan.json --out /tmp/clips --json
```

4. Join rendered clips if needed, normalising mixed sizes and silent clips:

```bash
smart-clipper stitch /tmp/clips/a.mp4 /tmp/clips/b.mp4 --out joined.mp4 --json
```

5. Add a voiceover by replacing the original audio or ducking it:

```bash
smart-clipper mux joined.mp4 voice.wav --out final.mp4 --mode duck --json
```

6. Branch on the exit code: `0` means the JSON report was written and outputs
   exist; `2` means bad input, a missing file, invalid plan JSON or an ffmpeg
   failure. Always read the JSON `ok` field and the returned clip paths.

## Rules

- Pass only local media files. Do not pass private client footage unless it is
  approved for the destination.
- Keep clip moments inside the source duration; the tool clamps an end past the
  end of the file and rejects empty or negative moments.
- Track samples are optional. Without them the crop stays centred.
- Do not claim subject tracking worked unless the report says `"mode":
  "subject"` and `samples_used` is greater than zero.
- ffmpeg re-encodes video, so keep the plan's `size` modest when speed matters.
