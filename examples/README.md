# Examples

Three real, public-domain clips and their clip plans. The sample files are short
low-resolution excerpts of videos published on Wikimedia Commons; no private or
client material is included.

| Plan | Public-domain source | Aspect |
| --- | --- | --- |
| `randomization.json` | *Randomization in clinical trials*, National Cancer Institute (public domain) | 9:16 |
| `solar-eclipse.json` | *2017 Total Solar Eclipse in the U.S.*, NASA (public domain) | 16:9 |
| `carbon-dioxide.json` | *A Year of Global Carbon Dioxide Measurements*, NASA (public domain) | 1:1 |

The `track` arrays hold subject-centre samples measured from the sample clips
(luminance centroid at two samples per second), so the 9:16 and 1:1 clips show
real crop-path planning instead of a static centre. The 16:9 plan has the same
aspect as its source, so it stays centred. No contact values, emails, phone
numbers or client identifiers appear in any example.

Each plan resolves its `source` relative to the plan file. Run all three from
the repository root:

```bash
smart-clipper clip examples/randomization.json --out /tmp/smart-clipper-demo --json
smart-clipper clip examples/solar-eclipse.json --out /tmp/smart-clipper-demo --json
smart-clipper clip examples/carbon-dioxide.json --out /tmp/smart-clipper-demo --json
```
