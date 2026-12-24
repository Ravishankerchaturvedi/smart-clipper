# smart-clipper

[![tests](https://github.com/Ravishankerchaturvedi/smart-clipper/actions/workflows/tests.yml/badge.svg)](https://github.com/Ravishankerchaturvedi/smart-clipper/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![ffmpeg](https://img.shields.io/badge/ffmpeg-required-orange)

**Cut long or wide video into short-form 9:16, 1:1 and 16:9 clips with optional subject-aware reframing, clip stitching and voiceover muxing, using ffmpeg and no API keys.**

Part #12 of the Influence Engine parts series (Make step).

## Problem

Turning a long recording into publishable short clips usually means opening an
editor, guessing crop windows and repeating the same export for every aspect.
Automated tools often require a paid API key or upload the footage to a cloud
service. `smart-clipper` keeps the job local: a small clip-plan JSON lists the
moments and aspect, optional subject-centre samples drive a smoothed crop path,
and ffmpeg does the rendering, stitching and voiceover muxing on your machine.
There is no network call and no credential in the package.

## Install

Requires Python 3.10+ and `ffmpeg`/`ffprobe` on `PATH`.

```bash
pip install git+https://github.com/Ravishankerchaturvedi/smart-clipper
```

On Debian or Ubuntu:

```bash
sudo apt-get install ffmpeg
```

Use it as a Hermes Agent skill:

```bash
hermes skills install https://raw.githubusercontent.com/Ravishankerchaturvedi/smart-clipper/main/skills/smart-clipper/SKILL.md
```

## Quickstart

A clip plan is a JSON file with a `source` video, an `aspect`, an optional
`size` and a list of `moments`. `source` is resolved relative to the plan
file. Optional `track` samples are `{t, cx, cy, found}` values where `t` is
seconds from the start of each clip and `cx`/`cy` are normalised to `0..1`.

```bash
smart-clipper clip examples/randomization.json --out /tmp/smart-clipper-demo --json
```

Real output (run on 2026-12-24; trimmed to the same shape returned by the
command):

```json
{
  "ok": true,
  "source": "../samples/randomization-sample.mp4",
  "source_meta": {
    "width": 320,
    "height": 180,
    "duration": 4.0,
    "has_audio": true
  },
  "aspect": "9:16",
  "size": 360,
  "output_dir": "/tmp/smart-clipper-demo",
  "clips": [
    {
      "path": "/tmp/smart-clipper-demo/clip-01-consent-and-randomisation.mp4",
      "start": 0.0,
      "end": 2.0,
      "duration": 2.0,
      "aspect": "9:16",
      "width": 360,
      "height": 640,
      "mode": "subject",
      "crop": [100, 180],
      "samples_used": 8,
      "index": 1,
      "label": "consent and randomisation"
    },
    {
      "path": "/tmp/smart-clipper-demo/clip-02-trial-arms.mp4",
      "start": 2.0,
      "end": 4.0,
      "duration": 2.0,
      "aspect": "9:16",
      "width": 360,
      "height": 640,
      "mode": "subject",
      "crop": [100, 180],
      "samples_used": 8,
      "index": 2,
      "label": "trial arms"
    }
  ]
}
```

The tool was first proved on the full 92-second public-domain video
*Randomization in clinical trials* (National Cancer Institute, Wikimedia
Commons, 1920x1080): a 10-14s moment rendered to a 360x640 9:16 MP4 with
ffmpeg. The three bundled examples are four-second excerpts from public-domain
Wikimedia Commons videos: the NCI randomization film, NASA's *2017 Total Solar
Eclipse in the U.S.* and NASA's *A Year of Global Carbon Dioxide Measurements*.
Their plans cover 9:16, 16:9 and 1:1. No client, personal or contact data is
included.

A missing plan is the documented bad-input case:

```bash
smart-clipper clip examples/missing.json --json
```

It prints `{"ok": false, "error": "plan not found: examples/missing.json"}` and
returns exit code `2`.

The other commands work on local files:

```bash
smart-clipper probe samples/randomization-sample.mp4 --json
smart-clipper stitch /tmp/smart-clipper-demo/clip-01-consent-and-randomisation.mp4 /tmp/smart-clipper-demo/clip-02-trial-arms.mp4 --out /tmp/smart-clipper-demo/joined.mp4 --json
smart-clipper mux /tmp/smart-clipper-demo/joined.mp4 voice.wav --out /tmp/smart-clipper-demo/final.mp4 --mode duck --json
```

## How it works

- `probe` reads the first video stream's width, height, codec and duration and
  checks whether an audio stream exists, using `ffprobe` JSON.
- `clip` parses the plan, probes the source once, then computes the largest
  crop with the target aspect. A landscape-to-9:16 cut keeps full height and
  crops width; a portrait-to-16:9 cut keeps full width and crops height.
- If the plan supplies `track` samples (or a `track_file`), the matching axis
  is mapped to pixel offsets, carried forward when `found` is false, smoothed
  with a small moving average and velocity-clamped so the crop does not
  whip-pan. Without usable samples the crop stays centred and the report says
  `"mode": "center"`.
- The crop path is turned into an ffmpeg piecewise-linear expression over time
  and applied while scaling to the output size (H.264/AAC MP4, `+faststart`).
- `stitch` normalises every input to one width, height, frame rate, pixel
  format and stereo AAC track (inserting silence for clips with no audio),
  then concatenates the normalised segments so mixed sources still join.
- `mux` copies the video stream and either replaces the audio with the
  voiceover or ducks the original under it with `amix`; a silent source falls
  back to replace.
- The package uses only the Python standard library and calls the local
  `ffmpeg` and `ffprobe` binaries. It makes no network requests, stores no
  credentials and has no telemetry.

## Use it with AI agents

Every command accepts `--json` and prints one JSON object on stdout. The exit
codes are stable and small enough to branch on:

- Exit code `0` means the operation finished and the report (including output
  paths) is in the JSON; rendered files exist on disk.
- Exit code `2` means bad input: a missing file or plan, invalid JSON, an
  invalid aspect, moment, mode or size, a missing ffmpeg binary, or an ffmpeg
  rendering failure. The JSON carries `{"ok": false, "error": "..."}`.

The report for `clip` includes each clip's `mode` (`subject` or `center`),
`width`, `height`, `duration`, `path` and `samples_used`, so an agent can
check what was actually rendered instead of assuming the crop followed a
subject. `stitch` returns the output dimensions, duration and audio presence;
`mux` returns the effective mode (`replace` or `duck`). A plan with an empty
`moments` list, a missing `source`, or a `track` entry without a numeric `t`
is rejected with exit code `2` before ffmpeg is called.

## Limits

- `ffmpeg` and `ffprobe` must be installed; the package declares no Python
  dependencies.
- Inputs are local files. There is no URL download, cloud storage, database or
  queue.
- Subject tracking is supplied by the caller as centre samples. The tool does
  not run a vision model and never calls an API, so it cannot invent a subject
  path on its own.
- There is no speech transcription, caption burn-in, text-to-speech or
  background-music library. Use `mux` with an audio file you already have.
- Clipping and stitching re-encode video with `libx264` (veryfast, CRF 20) to
  H.264/AAC; there is no hardware encoder path or lossless copy mode.
- The track's `t` values are relative to the start of each clip moment, not
  absolute timeline seconds.
- A moment ending past the source is clamped to the source duration; a moment
  that becomes empty is rejected.

## About

Built by Ravi Shanker Chaturvedi at RAD Media, Mumbai. smart-clipper comes from the Make step where we cut long footage into short reframed clips for content workflows; we build AI systems for growing businesses. Questions, bugs or a custom build: open an issue.
