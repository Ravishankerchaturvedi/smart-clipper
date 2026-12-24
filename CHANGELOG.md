# Changelog

## 0.1.0 — 2026-12-24

- First release: render clip plans into 9:16, 1:1 or 16:9 MP4s with an optional
  smoothed, velocity-clamped subject crop path; default to a centre crop.
- Add `probe`, `clip`, `stitch` and `mux` commands with one JSON object output.
- Normalize mixed clip sizes, frame rates and audio presence before stitching.
- Support replace and duck voiceover muxing without any API keys.
- Add offline unit tests, ffmpeg integration tests, three public-domain examples,
  a Hermes Agent skill and a static landing page.
