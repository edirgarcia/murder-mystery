"""Tests for the embroidery viewer/editor."""

import io
import json

import pyembroidery as pe
import pytest
from fastapi.testclient import TestClient

from app.embroidery.editor import (
    DeleteBlockOp,
    EditError,
    FlipOp,
    RecolorOp,
    RotateOp,
    ScaleOp,
    apply_edits,
    describe,
    read_pattern,
    write_pattern,
)
from app.main import app


def _sample_pes() -> bytes:
    """Three color blocks, each a small square of stitches."""
    p = pe.EmbPattern()
    for i, color in enumerate(["#ff0000", "#00ff00", "#0000ff"]):
        p.add_thread({"hex": color, "description": f"T{i}"})
        ox = i * 100
        p.add_stitch_absolute(pe.JUMP, ox, 0)
        for x, y in [(ox, 0), (ox + 50, 0), (ox + 50, 50), (ox, 50), (ox, 0)]:
            p.add_stitch_absolute(pe.STITCH, x, y)
        p.add_command(pe.TRIM)
        if i < 2:
            p.add_command(pe.COLOR_CHANGE)
    p.add_command(pe.END)
    buf = io.BytesIO()
    pe.write_pes(p, buf, {"version": 6})
    return buf.getvalue()


@pytest.fixture
def pes_bytes():
    return _sample_pes()


@pytest.fixture
def client():
    return TestClient(app)


class TestEditor:
    def test_read_describe(self, pes_bytes):
        info = describe(read_pattern(pes_bytes, "x.PES"))
        assert [b["color"] for b in info["blocks"]] == ["#ff0000", "#00ff00", "#0000ff"]
        assert info["width_mm"] == pytest.approx(25.0)
        assert info["height_mm"] == pytest.approx(5.0)

    def test_unsupported_extension(self, pes_bytes):
        with pytest.raises(EditError):
            read_pattern(pes_bytes, "x.txt")

    def test_garbage_file(self):
        with pytest.raises(EditError):
            read_pattern(b"not an embroidery file", "x.pes")

    def test_recolor_and_delete_round_trip(self, pes_bytes):
        p = apply_edits(
            read_pattern(pes_bytes, "x.pes"),
            [RecolorOp(op="recolor", block=0, color="#123456"), DeleteBlockOp(op="delete_block", block=1)],
        )
        again = describe(read_pattern(write_pattern(p, "pes"), "out.pes"))
        assert [b["color"] for b in again["blocks"]] == ["#123456", "#0000ff"]

    def test_rotate_90_swaps_dimensions(self, pes_bytes):
        info = describe(apply_edits(read_pattern(pes_bytes, "x.pes"), [RotateOp(op="rotate", degrees=90)]))
        assert info["width_mm"] == pytest.approx(5.0)
        assert info["height_mm"] == pytest.approx(25.0)

    def test_flip_horizontal_reverses_block_order_in_x(self, pes_bytes):
        info = describe(apply_edits(read_pattern(pes_bytes, "x.pes"), [FlipOp(op="flip", axis="horizontal")]))
        first_x = [b["stitches"][0] for b in info["blocks"]]
        assert first_x[0] > first_x[2]

    def test_scale(self, pes_bytes):
        info = describe(apply_edits(read_pattern(pes_bytes, "x.pes"), [ScaleOp(op="scale", factor=2)]))
        assert info["width_mm"] == pytest.approx(50.0)

    def test_cannot_delete_last_block(self, pes_bytes):
        ops = [DeleteBlockOp(op="delete_block", block=0)] * 3
        with pytest.raises(EditError):
            apply_edits(read_pattern(pes_bytes, "x.pes"), ops)

    @pytest.mark.parametrize("ext", ["pes", "dst", "jef", "exp", "vp3", "xxx", "svg", "png"])
    def test_all_export_formats(self, pes_bytes, ext):
        assert write_pattern(read_pattern(pes_bytes, "x.pes"), ext)


class TestRoutes:
    def test_preview(self, client, pes_bytes):
        res = client.post(
            "/api/em/preview",
            files={"file": ("bow.pes", pes_bytes)},
            data={"ops": json.dumps({"ops": [{"op": "recolor", "block": 2, "color": "#abcdef"}]})},
        )
        assert res.status_code == 200
        assert res.json()["blocks"][2]["color"] == "#abcdef"

    def test_preview_via_prod_prefix(self, client, pes_bytes):
        res = client.post("/embroidery/api/em/preview", files={"file": ("bow.pes", pes_bytes)})
        assert res.status_code == 200

    def test_bad_op(self, client, pes_bytes):
        res = client.post(
            "/api/em/preview",
            files={"file": ("bow.pes", pes_bytes)},
            data={"ops": json.dumps({"ops": [{"op": "explode"}]})},
        )
        assert res.status_code == 422

    def test_bad_file(self, client):
        res = client.post("/api/em/preview", files={"file": ("bow.pes", b"junk")})
        assert res.status_code == 400
        assert res.json()["detail"]["code"] in ("unreadable_file", "no_stitches")

    def test_error_code_for_unsupported_type(self, client, pes_bytes):
        res = client.post("/api/em/preview", files={"file": ("bow.docx", pes_bytes)})
        assert res.json()["detail"]["code"] == "unsupported_file_type"

    def test_export(self, client, pes_bytes):
        res = client.post(
            "/api/em/export",
            files={"file": ("my bow.pes", pes_bytes)},
            data={"format": "dst", "ops": json.dumps({"ops": [{"op": "rotate", "degrees": 180}]})},
        )
        assert res.status_code == 200
        assert 'filename="my_bow_edited.dst"' in res.headers["content-disposition"]
        assert read_pattern(res.content, "x.dst").stitches

    def test_export_bad_format(self, client, pes_bytes):
        res = client.post("/api/em/export", files={"file": ("b.pes", pes_bytes)}, data={"format": "exe"})
        assert res.status_code == 400
