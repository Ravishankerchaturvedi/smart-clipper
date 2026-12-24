import pytest

from smart_clipper import core


def test_parse_aspect_accepts_common_ratios():
    assert core.parse_aspect("9:16") == (9, 16)
    assert core.parse_aspect(" 16 : 9 ") == (16, 9)
    assert core.parse_aspect("1:1") == (1, 1)


@pytest.mark.parametrize("bad", ["", "9x16", "0:16", "16:-9", None])
def test_parse_aspect_rejects_bad_values(bad):
    with pytest.raises(core.ToolError):
        core.parse_aspect(bad)


def test_crop_geometry_portrait_landscape_and_square():
    portrait = core.crop_geometry(1920, 1080, "9:16")
    assert portrait["crop_h"] == 1080
    assert portrait["crop_w"] == 606
    assert portrait["axis"] == "x"
    assert portrait["slack"] == 1314

    landscape = core.crop_geometry(1920, 1080, "16:9")
    assert landscape["crop_w"] == 1920
    assert landscape["crop_h"] == 1080
    assert landscape["axis"] is None
    assert landscape["slack"] == 0

    square = core.crop_geometry(1920, 1080, "1:1")
    assert square["crop_w"] == 1080
    assert square["crop_h"] == 1080
    assert square["axis"] == "x"
    assert square["slack"] == 840


def test_output_dimensions_scale_from_base_size():
    assert core.output_dimensions("9:16", 360) == (360, 640)
    assert core.output_dimensions("16:9", 360) == (640, 360)
    assert core.output_dimensions("1:1", 360) == (360, 360)
    assert core.output_dimensions("9:16", 1080) == (1080, 1920)
    with pytest.raises(core.ToolError):
        core.output_dimensions("9:16", 8)


def test_smooth_subject_path_clamps_and_follows_centres():
    samples = [
        {"t": 0.0, "cx": 0.9, "cy": 0.5, "found": True},
        {"t": 1.0, "cx": 0.1, "cy": 0.5, "found": True},
        {"t": 2.0, "cx": 0.5, "cy": 0.5, "found": False},
    ]
    path = core.smooth_subject_path(samples, "x", 1920, 606, 1314)
    assert len(path) == 3
    assert all(0 <= item["offset"] <= 1312 for item in path)
    # velocity clamp keeps the first second from jumping the full frame
    assert abs(path[1]["offset"] - path[0]["offset"]) <= 1314 * 0.2 + 0.01


def test_smooth_subject_path_returns_empty_when_nothing_found():
    samples = [{"t": 0.0, "cx": 0.5, "cy": 0.5, "found": False}]
    assert core.smooth_subject_path(samples, "x", 1000, 500, 500) == []


def test_smooth_subject_path_requires_usable_slack():
    samples = [{"t": 0.0, "cx": 0.5, "cy": 0.5, "found": True}]
    assert core.smooth_subject_path(samples, "x", 1000, 1000, 0) == []
    assert core.smooth_subject_path(samples, "z", 1000, 500, 500) == []


def test_build_crop_expr_static_and_piecewise():
    assert core.build_crop_expr([], [], 100) == "50"
    assert core.build_crop_expr([0.0, 1.0], [12.0, 12.0], 100) == "12"
    expr = core.build_crop_expr([0.0, 1.0, 2.0], [10.0, 30.0, 40.0], 100)
    assert expr.startswith("max(0,min(100,")
    assert "if(lt(t,2)," in expr
    assert "if(lt(t,1)," in expr


def test_plan_reframe_uses_centre_without_track_and_subject_with_track():
    meta = {"width": 320, "height": 180, "duration": 4.0, "has_audio": False}
    center = core.plan_reframe(meta, "9:16", 360)
    assert center["mode"] == "center"
    assert center["out_w"] == 360 and center["out_h"] == 640

    tracked = core.plan_reframe(
        meta, "9:16", 360,
        samples=[{"t": 0, "cx": 0.2, "cy": 0.5}, {"t": 1, "cx": 0.8, "cy": 0.5}],
    )
    assert tracked["mode"] == "subject"
    assert tracked["samples_used"] == 2

    letterbox = core.plan_reframe(meta, "16:9", 360, samples=[{"t": 0, "cx": 0.5, "cy": 0.5}])
    assert letterbox["mode"] == "center"
