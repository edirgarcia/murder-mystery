"""Tests for image → embroidery conversion."""

import io
import json

import numpy as np
import pyembroidery as pe
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.embroidery import digitize as d
from app.embroidery.editor import EditError, describe, read_pattern
from app.main import app


def _png(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def _logo() -> bytes:
    """Red circle + blue square with a white hole, on a white background.

    Design spans x 20..380, y 40..250 of the 400×300 image.
    """
    im = Image.new("RGB", (400, 300), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 40, 220, 240], fill=(200, 30, 40))
    g.rectangle([250, 50, 380, 250], fill=(20, 60, 140))
    g.ellipse([285, 110, 345, 170], fill="white")
    return _png(im)


@pytest.fixture
def logo():
    return _logo()


@pytest.fixture
def client():
    return TestClient(app)


def _photo() -> bytes:
    y, x = np.mgrid[0:200, 0:300]
    arr = np.stack([x * 255 / 300, y * 255 / 200, (x + y) * 255 / 500], -1)
    arr += np.random.default_rng(1).normal(0, 12, arr.shape)
    return _png(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)))


class TestAnalyze:
    def test_flat_logo_is_good(self, logo):
        opts = d.DigitizeOptions(width_mm=80)
        a = d.analyze(d.prepare(logo, opts), opts)
        # White outside is background; the white hole inside the square stays.
        assert a["suggested_colors"] == 3
        assert a["verdict"] == "good"
        # Width applies to the design (background cropped away), not the image.
        assert a["width_mm"] == 80
        assert a["height_mm"] == pytest.approx(80 * 210 / 360, abs=1)
        assert a["hoop"] == "100×100"
        assert a["preview"].startswith("data:image/png;base64,")
        json.dumps(a)  # plain JSON types only

    def test_background_all_removes_holes_too(self, logo):
        opts = d.DigitizeOptions(width_mm=80, background="all")
        a = d.analyze(d.prepare(logo, opts), opts)
        assert a["colors_used"] == 2

    def test_background_keep(self, logo):
        opts = d.DigitizeOptions(width_mm=80, background="keep")
        a = d.analyze(d.prepare(logo, opts), opts)
        assert a["colors_used"] == 3  # white is stitched as a thread

    def test_photo_is_poor(self):
        opts = d.DigitizeOptions(width_mm=80)
        a = d.analyze(d.prepare(_photo(), opts), opts)
        assert a["verdict"] == "poor"
        assert {"code": "photo"} in a["warnings"]

    def _stripes(self) -> bytes:
        im = Image.new("RGB", (400, 300), "white")
        g = ImageDraw.Draw(im)
        for i in range(0, 400, 10):
            g.line([(i, 0), (i, 300)], fill="black", width=2)
        return _png(im)

    def test_thin_lines_become_outline_stitches(self):
        opts = d.DigitizeOptions(width_mm=60, background="all")
        a = d.analyze(d.prepare(self._stripes(), opts), opts)
        assert a["lines"] >= 30  # one per stripe (≈0.3 mm wide)
        assert not any(w["code"] in ("thin_detail", "detail_lost") for w in a["warnings"])

    def test_fine_detail_warning_without_outlines(self):
        opts = d.DigitizeOptions(width_mm=60, background="all", outlines="off")
        a = d.analyze(d.prepare(self._stripes(), opts), opts)
        assert a["lines"] == 0
        assert any(w["code"] == "thin_detail" for w in a["warnings"])

    def test_hairlines_are_reported_as_lost_detail(self):
        im = Image.new("RGB", (400, 300), "white")
        g = ImageDraw.Draw(im)
        for i in range(0, 400, 12):
            g.line([(i, 0), (400 - i, 300)], fill="black", width=1)
        opts = d.DigitizeOptions(width_mm=80, background="all")
        a = d.analyze(d.prepare(_png(im), opts), opts)
        assert a["verdict"] == "poor"
        assert any(w["code"] == "detail_lost" for w in a["warnings"])

    def test_clean_logo_loses_little(self, logo):
        opts = d.DigitizeOptions(width_mm=80)
        a = d.analyze(d.prepare(logo, opts), opts)
        assert a["lost_pct"] < 5

    def test_too_few_colors_warning(self, logo):
        opts = d.DigitizeOptions(width_mm=80, colors=1)
        a = d.analyze(d.prepare(logo, opts), opts)
        assert {"code": "few_colors", "value": 3} in a["warnings"]

    def test_transparent_background(self):
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle([50, 50, 150, 150], fill=(0, 128, 0, 255))
        opts = d.DigitizeOptions(width_mm=50)
        a = d.analyze(d.prepare(_png(im), opts), opts)
        assert a["colors_used"] == 1

    def test_not_an_image(self):
        with pytest.raises(EditError) as e:
            d.prepare(b"nope", d.DigitizeOptions())
        assert e.value.code == "unreadable_image"

    def test_blank_image(self):
        with pytest.raises(EditError) as e:
            d.prepare(_png(Image.new("RGB", (100, 100), "white")), d.DigitizeOptions())
        assert e.value.code == "empty_image"


def _aa(draw, size=(500, 400)) -> Image.Image:
    """Draw at 4× and downscale, so edges are anti-aliased like real artwork."""
    s = 4
    im = Image.new("RGB", (size[0] * s, size[1] * s), "white")
    draw(ImageDraw.Draw(im), s)
    return im.resize(size, Image.Resampling.LANCZOS)


def _bird(g, s):
    g.ellipse([60 * s, 120 * s, 360 * s, 340 * s], fill=(30, 75, 155))  # body
    g.ellipse([250 * s, 60 * s, 420 * s, 210 * s], fill=(42, 91, 176))  # head: close shade
    g.polygon([(60 * s, 200 * s), (0, 140 * s), (10 * s, 260 * s)], fill=(55, 104, 192))  # tail: close shade
    g.ellipse([120 * s, 180 * s, 260 * s, 280 * s], fill=(36, 84, 168))  # wing: close shade
    g.ellipse([340 * s, 110 * s, 362 * s, 132 * s], fill=(220, 30, 40))  # small red eye
    g.polygon([(415 * s, 125 * s), (470 * s, 140 * s), (415 * s, 155 * s)], fill=(245, 190, 30))  # beak


class TestColorPlanning:
    def _analyze(self, data: bytes, **kw):
        opts = d.DigitizeOptions(width_mm=80, **kw)
        return d.analyze(d.prepare(data, opts), opts)

    @pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
    def test_close_shades_merge_but_small_distinct_color_stays(self, fmt):
        a = self._analyze(_png(_aa(_bird), fmt))
        assert a["colors_used"] == 3
        main, *accents = a["palette"]
        assert len(main["shades"]) >= 3  # blue shades collapsed into one thread
        hexes = [p["color"] for p in accents]
        reds = [h for h in hexes if int(h[1:3], 16) > 180 and int(h[3:5], 16) < 80]
        assert reds, f"red eye was lost: {hexes}"  # only ~0.5% of the area

    def test_reducing_threads_merges_similar_colors_first(self):
        a = self._analyze(_png(_aa(_bird)), colors=2)
        # Red + yellow merge into one warm accent rather than vanishing into blue.
        assert a["colors_used"] == 2
        warm = a["palette"][1]["color"]
        assert int(warm[1:3], 16) > 150  # still a warm (red-ish) channel

    def test_cel_shading_merges_but_dark_accent_stays(self):
        """Highlight/base/shadow of one blue → one thread; a teal accent and a
        cream fin with its own shading stay as separate threads (modeled on a
        real cel-shaded character image)."""

        def creature(g, s):
            g.ellipse([40 * s, 60 * s, 460 * s, 360 * s], fill=(133, 205, 226))  # base light blue
            g.ellipse([60 * s, 220 * s, 300 * s, 350 * s], fill=(107, 167, 183))  # shadow
            g.ellipse([300 * s, 230 * s, 450 * s, 340 * s], fill=(90, 141, 161))  # deep shadow
            g.ellipse([120 * s, 80 * s, 300 * s, 160 * s], fill=(166, 217, 233))  # highlight
            g.polygon([(200 * s, 60 * s), (250 * s, 0), (300 * s, 60 * s)], fill=(39, 100, 128))  # teal crest
            g.rectangle([0, 150 * s, 60 * s, 260 * s], fill=(241, 239, 200))  # cream fin
            g.rectangle([0, 210 * s, 60 * s, 260 * s], fill=(199, 194, 160))  # fin shading

        a = self._analyze(_png(_aa(creature)))
        assert a["colors_used"] == 3, [(p["color"], p["shades"]) for p in a["palette"]]
        assert len(a["palette"][0]["shades"]) >= 3  # the shaded body is one thread
        assert a["verdict"] == "good"
        assert a["lost_pct"] < 5  # merging shading on purpose isn't "lost detail"

    def test_textile_delta_e_weights_lightness_less(self):
        lab = d.rgb_to_lab(np.array([[138, 207, 227], [102, 160, 176], [39, 100, 128]], dtype=float))
        shade = float(d.delta_e94_textile(lab[0], lab[1]))  # same hue, darker
        assert shade < d.MERGE_DE < float(d.delta_e94_textile(lab[0], lab[2]))

    def test_clearly_different_blues_stay_separate(self):
        def navy_sky(g, s):
            g.rectangle([20 * s, 20 * s, 480 * s, 380 * s], fill=(20, 40, 100))
            g.ellipse([120 * s, 80 * s, 380 * s, 320 * s], fill=(120, 180, 230))

        assert self._analyze(_png(_aa(navy_sky)))["colors_used"] == 2

    def test_gradient_does_not_collapse_through_chained_merges(self):
        a = self._analyze(_photo())
        assert a["distinct_colors"] > d.MAX_COLORS
        assert a["verdict"] == "poor"

    def test_lab_conversion(self):
        lab = d.rgb_to_lab(np.array([[255, 255, 255], [0, 0, 0], [255, 0, 0]]))
        assert lab[0] == pytest.approx([100, 0, 0], abs=0.5)
        assert lab[1] == pytest.approx([0, 0, 0], abs=0.5)
        assert lab[2] == pytest.approx([53.2, 80.1, 67.2], abs=0.5)


def _outlined_disk() -> bytes:
    """Light-blue disk with a thin black outline and a thin black stroke across
    it, on a transparent background — like line art in a cartoon."""
    s = 4
    im = Image.new("RGBA", (400 * s, 400 * s), (0, 0, 0, 0))
    g = ImageDraw.Draw(im)
    g.ellipse([20 * s, 20 * s, 380 * s, 380 * s], fill=(140, 205, 225, 255), outline=(5, 5, 5, 255), width=3 * s)
    g.line([(80 * s, 200 * s), (320 * s, 200 * s)], fill=(5, 5, 5, 255), width=3 * s)
    return _png(im.resize((400, 400), Image.Resampling.LANCZOS))


class TestOutlines:
    """Thin strokes are traced and sewn as outline stitches on top of fills."""

    def _prep(self, **kw):
        opts = d.DigitizeOptions(width_mm=60, **kw)
        return d.prepare(_outlined_disk(), opts), opts

    def test_strokes_are_traced(self):
        p, opts = self._prep()
        a = d.analyze(p, opts)
        # Circle ≈ π·60 mm ≈ 188 mm plus a 36 mm stroke.
        assert 180 < a["line_mm"] < 260
        assert a["colors_used"] == 2
        black = next(c for c in a["palette"] if c["color"] < "#202020")
        assert black["line_mm"] > 150

    def test_outline_is_sewn_last_on_top(self):
        p, opts = self._prep()
        pattern = d.build_pattern(p, opts, "x")
        assert pattern.threadlist[-1].hex_color() < "#202020"  # black last
        assert len(pattern.threadlist) == 2  # no extra thread change

    def test_fill_extends_under_the_outline(self):
        p, _ = self._prep()
        k = len(p.palette)
        blue = int(np.argmax(p.palette.sum(axis=1)))
        # The stroke across the middle row is covered by blue fill underneath.
        row = p.labels[p.labels.shape[0] // 2]
        mid = row[len(row) // 4 : 3 * len(row) // 4]
        assert (mid == blue).all() and k not in mid

    def test_bold_sews_each_step_three_times(self):
        p_bold, o_bold = self._prep(outlines="bold")
        p_fine, o_fine = self._prep(outlines="fine")
        count = lambda p, o: sum(1 for s in d.build_pattern(p, o, "x").stitches if s[2] == pe.STITCH)
        assert count(p_bold, o_bold) > count(p_fine, o_fine) + 100

    def test_off_restores_fill_only(self):
        p, opts = self._prep(outlines="off")
        assert p.lines == []
        assert d.analyze(p, opts)["lines"] == 0

    def test_skeleton_tracing_splits_at_junctions(self):
        skel = np.zeros((21, 21), dtype=bool)
        skel[10, 0:21] = True  # horizontal
        skel[0:10, 10] = True  # vertical branch up from the middle → a T
        paths = d._trace_skeleton(skel)
        assert len(paths) == 3, [len(p) for p, _ in paths]  # one stroke per arm, no slivers
        assert sorted(len(p) for p, _ in paths)[0] >= 9
        assert sum(1 for _, joined in paths if not joined) == 3  # each arm has a free end


class TestBuild:
    def test_pattern_round_trips_through_pes(self, logo):
        opts = d.DigitizeOptions(width_mm=80)
        pattern = d.build_pattern(d.prepare(logo, opts), opts, "logo")
        buf = io.BytesIO()
        pe.write_pes(pattern, buf, {"version": 6})
        info = describe(read_pattern(buf.getvalue(), "logo.pes"))
        assert len(info["blocks"]) == 3
        assert info["width_mm"] == pytest.approx(80, abs=1.5)
        assert info["height_mm"] == pytest.approx(80 * 210 / 360, abs=1.5)
        assert info["stitch_count"] > 1000

    def test_stitch_lengths_are_sane(self, logo):
        opts = d.DigitizeOptions(width_mm=80)
        pattern = d.build_pattern(d.prepare(logo, opts), opts, "logo")
        prev = None
        for x, y, cmd in pattern.stitches:
            if cmd == pe.STITCH and prev is not None:
                assert np.hypot(x - prev[0], y - prev[1]) <= d.STITCH_MM * 10 + 1.5  # integer rounding
            if cmd in (pe.STITCH, pe.JUMP):
                prev = (x, y)

    def test_coverage_matches_shapes(self, logo):
        """Stitches stay inside the shapes: none in the white gap between them."""
        opts = d.DigitizeOptions(width_mm=80)
        pattern = d.build_pattern(d.prepare(logo, opts), opts, "logo")
        # Gap between circle (x≤220) and square (x≥250); design x starts at 20
        # and 360 image px span 80 mm → gap ≈ 44.4..51.1 mm from the left edge.
        xs = [x for x, y, c in pattern.stitches if c == pe.STITCH]
        left = min(xs)
        assert not any(455 < x - left < 500 for x in xs)


class TestRoutes:
    def test_analyze(self, client, logo):
        res = client.post(
            "/api/em/image/analyze",
            files={"file": ("logo.png", logo)},
            data={"options": json.dumps({"width_mm": 70})},
        )
        assert res.status_code == 200
        assert res.json()["width_mm"] == 70

    def test_digitize_returns_pes(self, client, logo):
        res = client.post("/api/em/image/digitize", files={"file": ("my logo.png", logo)})
        assert res.status_code == 200
        assert 'filename="my_logo.pes"' in res.headers["content-disposition"]
        assert read_pattern(res.content, "x.pes").stitches

    def test_bad_options(self, client, logo):
        res = client.post(
            "/api/em/image/analyze",
            files={"file": ("logo.png", logo)},
            data={"options": json.dumps({"width_mm": 5000})},
        )
        assert res.status_code == 422
        assert res.json()["detail"]["code"] == "invalid_options"

    def test_bad_image(self, client):
        res = client.post("/api/em/image/analyze", files={"file": ("x.png", b"junk")})
        assert res.status_code == 400
        assert res.json()["detail"]["code"] == "unreadable_image"
