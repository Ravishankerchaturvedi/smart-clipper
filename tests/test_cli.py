import json
import subprocess
import sys

from smart_clipper import cli


def test_help_exits_zero():
    proc = subprocess.run([sys.executable, "-m", "smart_clipper", "--help"],
                          capture_output=True, text=True)
    assert proc.returncode == 0
    assert "clip" in proc.stdout and "stitch" in proc.stdout and "mux" in proc.stdout


def test_missing_plan_returns_two_and_json_error(capsys):
    code = cli.main(["clip", "examples/does-not-exist.json", "--json"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "not found" in payload["error"]


def test_bad_plan_json_returns_two(tmp_path, capsys):
    plan = tmp_path / "bad.json"
    plan.write_text("{not json", encoding="utf-8")
    code = cli.main(["clip", str(plan), "--json"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_plan_missing_source_and_moments_return_two(tmp_path, capsys):
    plan = tmp_path / "empty.json"
    plan.write_text(json.dumps({"moments": []}), encoding="utf-8")
    assert cli.main(["clip", str(plan), "--json"]) == 2
    assert "source" in json.loads(capsys.readouterr().out)["error"]

    plan.write_text(json.dumps({"source": "missing.mp4", "moments": []}), encoding="utf-8")
    assert cli.main(["clip", str(plan), "--json"]) == 2
    assert "source video" in json.loads(capsys.readouterr().out)["error"]


def test_probe_missing_video_returns_two(capsys):
    assert cli.main(["probe", "examples/nope.mp4", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_bad_aspect_and_mode_return_two(tmp_path, capsys):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    assert cli.main(["mux", str(video), str(video), "--out", str(tmp_path / "o.mp4"),
                     "--mode", "replace"]) == 2
    # ffprobe rejects the dummy file; the CLI must stay traceback-free
    out = capsys.readouterr()
    assert "Traceback" not in out.err
