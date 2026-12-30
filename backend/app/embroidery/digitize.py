"""Turn a raster image (PNG/JPG/…) into a fill-stitch embroidery pattern.

pyembroidery only reads/writes stitch files, so the digitizing lives here:

1. Load + resize to a working grid (~0.1 mm per pixel).
2. Separate the background (transparency, or a solid color touching the edge).
3. Reduce the foreground to N thread colors (median cut + k-means).
4. Clean up: mode filter, then merge specks smaller than MIN_REGION_MM2 into
   their surroundings so they don't leave holes.
5. Analyze complexity (colors needed, photo-likeness, fine detail, regions,
   stitch estimate) so the UI can say whether the image will stitch well.
6. Fill each color with back-and-forth rows (tatami): rows are split into
   sections that can be sewn continuously. Elongated shapes are filled along
   their long axis; a sparse underlay at right angles goes underneath, and
   rows run slightly past the edge to make up for the thread pulling in.
7. Route the stitching (see routing.py): join sections and outline strokes
   with running stitches instead of jumps wherever a hidden path exists, and
   order the colors so the jump threads that remain get sewn over.

Coordinates in the output pattern are in 1/10 mm, Y pointing down.
"""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pyembroidery as pe
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from pydantic import BaseModel, Field
from pyembroidery.EmbThreadPec import get_thread_set
from scipy import ndimage

from . import routing
from .editor import EditError
from .routing import Piece

Image.MAX_IMAGE_PIXELS = 40_000_000

MAX_COLORS = 12
MAX_SIDE_PX = 1200  # working grid cap
TARGET_PX_MM = 0.1
STITCH_MM = 3.0  # fill stitch length
MIN_STITCH_MM = 0.5  # shorter needle moves are merged away
MIN_REGION_MM2 = 1.0  # smaller color specks are merged into neighbors
THIN_MM = 1.0  # features narrower than this are hard to fill-stitch
TRIM_MM = 4.0  # travel farther than this gets a trim
LOCK_MM = 0.4
# Coverage. A fill alone lets fabric show between rows and pulls away from
# its edges; these are the standard remedies.
UNDERLAY_SPACING_MM = 2.0  # sparse first layer, at right angles to the fill
UNDERLAY_INSET_MM = 0.6  # kept inside the shape so it never peeks out
PULL_COMP_MM = 0.2  # each fill row runs this far past the edge at both ends
ELONGATED = 1.6  # length/width ratio from which a shape is filled along its long axis
ANGLE_STEP_DEG = 15  # automatic fill directions are rounded to this
STITCHES_PER_MINUTE = 600

# Complexity thresholds.
THIN_WARN = 0.15
THIN_POOR = 0.30
LOST_WARN = 0.10
LOST_POOR = 0.25
REGIONS_WARN = 120
STITCHES_WARN = 50_000
SMALL_DESIGN_MM = 15.0

HOOPS_MM = [(100, 100), (130, 180), (160, 260), (200, 300)]


class DigitizeOptions(BaseModel):
    colors: int | None = Field(None, ge=1, le=MAX_COLORS)  # None = auto
    width_mm: float = Field(80, ge=10, le=300)
    spacing_mm: float = Field(0.4, ge=0.25, le=1.0)  # distance between fill rows
    angle: float = Field(45, ge=-180, le=180)  # fill direction, degrees
    # auto: elongated shapes are filled along their long axis, the rest at `angle`.
    direction: Literal["auto", "fixed"] = "auto"
    underlay: bool = True  # sparse cross layer under every fill
    # keep: stitch everything; outside: drop the edge color where it touches
    # the edge; all: drop that color everywhere (holes become bare fabric).
    background: Literal["keep", "outside", "all"] = "outside"
    # Thin strokes: bold = triple (bean) stitch, fine = single run, off = fill.
    outlines: Literal["bold", "fine", "off"] = "bold"


@dataclass
class Prepared:
    labels: np.ndarray  # (h, w) int: 0..k-1 colors, k = background
    palette: np.ndarray  # (k, 3) uint8
    px_mm: float
    width_mm: float
    height_mm: float
    plan: "ColorPlan"
    specks_merged: int
    lost_pct: float  # share of fill pixels the cleanup changed (lines excluded)
    lines: list = field(default_factory=list)  # list[Line], sewn on top of fills
    planned: np.ndarray | None = None  # labels before cleanup, lines included
    line_share: np.ndarray | None = None  # per color: share of its pixels sewn as lines


# --- Loading ---------------------------------------------------------------


def _load(data: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Image.DecompressionBombError as exc:
        raise EditError("image_too_large", "Image has too many pixels") from exc
    except Exception as exc:
        raise EditError("unreadable_image", f"Could not read image: {exc}") from exc
    return img.convert("RGBA")


def _edge_color(rgba: np.ndarray) -> np.ndarray | None:
    """The color covering most of the image edge, if one clearly dominates."""
    rgb = rgba[..., :3].astype(np.int16)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    keys = (border // 16).astype(np.int32)
    keys = keys[:, 0] * 256 + keys[:, 1] * 16 + keys[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    if counts.max() < 0.5 * len(border):
        return None
    return border[keys == values[counts.argmax()]].mean(axis=0)


def _background_mask(rgba: np.ndarray, mode: str, ref: np.ndarray | None) -> np.ndarray:
    """Transparent pixels, or (without transparency) pixels near `ref`.

    In "outside" mode only `ref`-colored areas connected to the edge count,
    so white inside a logo stays.
    """
    bg = rgba[..., 3] < 128
    if mode == "keep" or bg.any() or ref is None:
        return bg
    rgb = rgba[..., :3].astype(np.int16)
    near = np.linalg.norm(rgb - ref, axis=-1) < 40
    if mode == "all":
        return near
    comp, _ = ndimage.label(near)
    edge_ids = np.unique(np.concatenate([comp[0], comp[-1], comp[:, 0], comp[:, -1]]))
    edge_ids = edge_ids[edge_ids != 0]
    return np.isin(comp, edge_ids)


# --- Color reduction -------------------------------------------------------
#
# Colors are compared in CIELAB, where distance (ΔE) tracks perceived
# difference, instead of RGB. Strategy:
#   1. Over-cluster into up to OVERCLUSTER colors, seeding farthest-color-first
#      over a color histogram, so a small but distinct color (a red eye on a
#      blue bird) always gets its own cluster instead of being averaged away.
#   2. Drop colors too small to stitch, and anti-aliasing fringe: a color that
#      is a blend of two others AND only appears as thin edges.
#   3. Repeatedly merge the two perceptually closest colors, until none are
#      closer than MERGE_DE (auto) or the requested count is reached. Merging
#      goes by similarity, not area: shades of one blue collapse first, and a
#      distinct color survives longest.

OVERCLUSTER = 24
MERGE_DE = 10.5  # CIE94-textile; shading pairs measured <=8.5, distinct colors >=12.8
MIN_COLOR_MM2 = 2.0  # a color covering less can't be stitched meaningfully
BLEND_DE = 8.0  # max distance from the line between two colors to count as a blend
FRINGE_SURVIVE = 0.35  # blends with less of their area left after erosion are edges
FRINGE_MAX_SHARE = 0.35  # JPEG+anti-aliasing fringe measured ~10-16%; photo noise ~85%
PHOTO_DE = 9.0  # mean ΔE to the thread colors above this looks like a photo
MAX_SHADES = 8

_SRGB_TO_XYZ = np.array(
    [[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]]
)
_D65 = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255, shape (..., 3)) → CIELAB (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    t = (c @ _SRGB_TO_XYZ.T) / _D65
    f = np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e94_textile(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIE94 color difference with the textile weights (kL=2, K1=0.048, K2=0.014).

    Lightness differences count half as much as hue/saturation differences,
    so a lighter or darker version of a color (cel shading, highlights)
    reads as the same thread while a different hue stays distinct. Uses the
    mean chroma of the pair so the result is symmetric.
    """
    l1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    l2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    dl, dc = l1 - l2, c1 - c2
    dh2 = np.maximum((a1 - a2) ** 2 + (b1 - b2) ** 2 - dc**2, 0)
    c = (c1 + c2) / 2
    return np.sqrt((dl / 2.0) ** 2 + (dc / (1 + 0.048 * c)) ** 2 + dh2 / (1 + 0.014 * c) ** 2)


def _nearest(points: np.ndarray, centers: np.ndarray) -> np.ndarray:
    out = np.empty(len(points), dtype=np.int32)
    for start in range(0, len(points), 100_000):
        chunk = points[start : start + 100_000]
        d = ((chunk[:, None, :] - centers[None, :, :]) ** 2).sum(axis=-1)
        out[start : start + 100_000] = d.argmin(axis=1)
    return out


def _hex(c: np.ndarray) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(round(v)) for v in c))


@dataclass
class _Group:
    """One candidate thread: a weighted bundle of over-clusters (shades)."""

    lab: np.ndarray
    rgb: np.ndarray
    count: float
    members: list[int]


def _merge_closest(groups: list[_Group], member_de: np.ndarray, member_w: np.ndarray, stop) -> list[_Group]:
    """Agglomerative merge with area-weighted average linkage: two groups are
    as far apart as their shades are on average. Unlike merging centroids
    step by step, a smooth gradient can't chain into one thread; unlike
    complete linkage, a 3-tone shaded area (highlight/base/shadow) is judged
    by its typical colors rather than its two extremes."""
    groups = [_Group(g.lab.copy(), g.rgb.copy(), g.count, list(g.members)) for g in groups]
    while len(groups) > 1:
        n = len(groups)
        d = np.full((n, n), 1e9)
        for i in range(n):
            for j in range(i + 1, n):
                wi, wj = member_w[groups[i].members], member_w[groups[j].members]
                block = member_de[np.ix_(groups[i].members, groups[j].members)]
                d[i, j] = d[j, i] = float(wi @ block @ wj / (wi.sum() * wj.sum()))
        i, j = np.unravel_index(d.argmin(), d.shape)
        if stop(len(groups), d[i, j]):
            break
        a, b = groups[i], groups[j]
        w = a.count + b.count
        a.lab = (a.lab * a.count + b.lab * b.count) / w
        a.rgb = (a.rgb * a.count + b.rgb * b.count) / w
        a.count = w
        a.members += b.members
        groups.pop(j)
    return groups


@dataclass
class ColorPlan:
    pixel_labels: np.ndarray  # final color index per foreground pixel
    palette: np.ndarray  # (k, 3) uint8
    shades: list[list[str]]  # hex shades merged into each final color
    distinct: int  # perceptually distinct colors found (uncapped)
    suggested: int  # what "auto" picks (distinct, capped at MAX_COLORS)
    mean_de: float  # mean ΔE between pixels and their thread color
    photo_de: float  # same, for the auto palette (photo detection)


def plan_colors(
    rgba: np.ndarray, fg: np.ndarray, px_mm: float, k_req: int | None, bg_rgb: np.ndarray | None = None
) -> ColorPlan:
    """Pick thread colors for the foreground pixels. `bg_rgb` (the removed
    background color, if any) counts as a blend endpoint for fringe detection."""
    rgb = rgba[..., :3][fg].astype(np.int64)
    n = len(rgb)

    # 1. Histogram on a 32-level grid: fast, and lets small colors be seeded.
    key = ((rgb[:, 0] >> 3) << 10) | ((rgb[:, 1] >> 3) << 5) | (rgb[:, 2] >> 3)
    _, inverse, counts = np.unique(key, return_inverse=True, return_counts=True)
    inverse = inverse.ravel()
    bin_rgb = np.stack([np.bincount(inverse, weights=rgb[:, ch]) for ch in range(3)], axis=1) / counts[:, None]
    bin_lab = rgb_to_lab(bin_rgb)

    px_area = px_mm * px_mm
    support = max(4, int(0.25 * MIN_COLOR_MM2 / px_area))
    cand = np.nonzero(counts >= support)[0]
    if not len(cand):
        cand = np.array([counts.argmax()])
    seeds = [cand[counts[cand].argmax()]]
    dist = np.linalg.norm(bin_lab[cand] - bin_lab[seeds[0]], axis=1)
    while len(seeds) < OVERCLUSTER and dist.max() > 2.0:
        j = int(dist.argmax())
        seeds.append(cand[j])
        dist = np.minimum(dist, np.linalg.norm(bin_lab[cand] - bin_lab[cand[j]], axis=1))
    centers = bin_lab[seeds].copy()
    for _ in range(8):  # count-weighted Lloyd over bins
        a = _nearest(bin_lab, centers)
        for c in range(len(centers)):
            m = a == c
            if m.any():
                centers[c] = (bin_lab[m] * counts[m, None]).sum(axis=0) / counts[m].sum()
    a = _nearest(bin_lab, centers)
    k0 = len(centers)
    c_count = np.bincount(a, weights=counts, minlength=k0)
    nonzero = np.maximum(c_count, 1)[:, None]
    c_lab = np.stack([np.bincount(a, weights=bin_lab[:, ch] * counts, minlength=k0) for ch in range(3)], 1) / nonzero
    c_rgb = np.stack([np.bincount(a, weights=bin_rgb[:, ch] * counts, minlength=k0) for ch in range(3)], 1) / nonzero
    pix_cluster = a[inverse]

    # 2. Drop unstitchable specks and anti-aliasing fringe.
    alive = (c_count * px_area >= MIN_COLOR_MM2) & (c_count > 0)
    if not alive.any():
        alive[c_count.argmax()] = True
    big = np.nonzero(alive)[0]
    endpoints = [c_lab[c] for c in big]
    if bg_rgb is not None:
        endpoints.append(rgb_to_lab(np.asarray(bg_rgb, dtype=np.float64)))
    if len(big) >= 2 and len(endpoints) >= 3:
        img = np.full(fg.shape, -1, dtype=np.int32)
        img[fg] = pix_cluster
        r = max(1, int(round(0.2 / px_mm)))
        erode = _disk(r)
        fringe: list[int] = []
        for ci, c in enumerate(big):
            others = [e for ei, e in enumerate(endpoints) if ei != ci]
            is_blend = False
            for ii in range(len(others)):
                for jj in range(ii + 1, len(others)):
                    p, q = others[ii], others[jj]
                    seg = q - p
                    t = float(np.dot(c_lab[c] - p, seg) / max(np.dot(seg, seg), 1e-9))
                    if 0.1 < t < 0.9 and np.linalg.norm(c_lab[c] - (p + t * seg)) < BLEND_DE:
                        is_blend = True
                        break
                if is_blend:
                    break
            if is_blend:
                mask = img == c
                survive = ndimage.binary_erosion(mask, structure=erode).sum() / max(mask.sum(), 1)
                if survive < FRINGE_SURVIVE:
                    fringe.append(c)
        # Only real anti-aliasing is removed. If "fringe" covers a big share,
        # the image is noisy or photographic and those colors are content.
        if fringe and c_count[fringe].sum() <= FRINGE_MAX_SHARE * n:
            alive[fringe] = False
    alive_ids = np.nonzero(alive)[0]

    # 3. Merge by perceived similarity.
    member_de = delta_e94_textile(c_lab[:, None], c_lab[None, :])
    base = [_Group(c_lab[c].copy(), c_rgb[c].copy(), float(c_count[c]), [int(c)]) for c in alive_ids]
    distinct = len(_merge_closest(base, member_de, c_count, lambda k, d: d >= MERGE_DE))
    suggested = min(distinct, MAX_COLORS)
    auto_groups = _merge_closest(base, member_de, c_count, lambda k, d: k <= suggested)
    target = min(k_req, len(base)) if k_req else suggested
    groups = auto_groups if target == suggested else _merge_closest(base, member_de, c_count, lambda k, d: k <= target)

    def assign(groups: list[_Group]) -> tuple[np.ndarray, float]:
        """Over-cluster → group index (dropped clusters go to the nearest group)."""
        gmap = np.empty(k0, dtype=np.int32)
        for gi, g in enumerate(groups):
            gmap[g.members] = gi
        g_lab = np.array([g.lab for g in groups])
        dropped = np.setdiff1d(np.arange(k0), alive_ids)
        if len(dropped):
            gmap[dropped] = _nearest(c_lab[dropped], g_lab)
        de = np.linalg.norm(bin_lab - g_lab[gmap[a]], axis=1)
        return gmap, float((de * counts).sum() / n)

    gmap, mean_de = assign(groups)
    _, photo_de = assign(auto_groups)

    # Largest colors first; shades listed by area.
    order = sorted(range(len(groups)), key=lambda gi: -groups[gi].count)
    remap = np.empty(len(groups), dtype=np.int32)
    remap[order] = np.arange(len(groups))
    palette = np.array([np.round(groups[gi].rgb) for gi in order]).clip(0, 255).astype(np.uint8)
    shades = [
        [_hex(c_rgb[m]) for m in sorted(groups[gi].members, key=lambda m: -c_count[m])][:MAX_SHADES]
        for gi in order
    ]
    return ColorPlan(remap[gmap[pix_cluster]], palette, shades, distinct, suggested, mean_de, photo_de)


# --- Line art (outlines) ---------------------------------------------------
#
# Fill rows (0.4 mm apart) can't draw a line narrower than a thread: a thin
# line either falls between rows or is crossed by stitches too short to
# keep, and cleanup erodes it further. So parts of a color narrower than
# THIN_MM are traced down their center line and sewn as a running ("fine")
# or triple/bean ("bold") stitch on top of the fills, the way digitizers
# handle line art.

LINE_MIN_LEN_MM = 1.5  # shorter strokes (corner tips, nubs) stay as fill
LINE_STITCH_MM = 2.0  # running-stitch length; short so curves stay smooth
LINE_SIMPLIFY_MM = 0.1  # center-line simplification tolerance
LINE_PREVIEW_MM = {"bold": 0.6, "fine": 0.35}  # apparent thread width
LINE_MAX_PIECES = 400  # more separate thin bits in one color = texture/noise, not strokes
LINE_ART_SHARE = 0.30  # colors at least this much strokes are sewn last, on top
LINE_MIN_SEGMENT_MM = 0.3  # shorter pieces are skeleton noise

_NBRS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


@dataclass
class Line:
    color: int
    points: np.ndarray  # (n, 2) float, pixel coords (x, y)


def _trace_skeleton(skel: np.ndarray) -> list[tuple[list[tuple[int, int]], bool]]:
    """Split a 1-px skeleton into paths between endpoints/junctions.

    Returns (pixels as (y, x), both_ends_are_junctions) per path; closed
    loops come back as one path.
    """
    pix = set(zip(*(a.tolist() for a in np.nonzero(skel))))

    def nbrs(q):
        y, x = q
        return [(y + dy, x + dx) for dy, dx in _NBRS if (y + dy, x + dx) in pix]

    deg = {q: len(nbrs(q)) for q in pix}
    nodes = {q for q, n in deg.items() if n != 2}
    seen: set[frozenset] = set()
    paths = []

    # With 8-connectivity a junction is usually a small clump of pixels that
    # all have 3+ neighbors. Treat each clump as ONE junction: edges inside it
    # are not paths, so a T-junction yields 3 strokes, not 8 slivers.
    cluster: dict[tuple[int, int], int] = {}
    for n0 in nodes:
        if n0 in cluster:
            continue
        cid, stack = len(cluster), [n0]
        cluster[n0] = cid
        while stack:
            c = stack.pop()
            for q in nbrs(c):
                if q in nodes and q not in cluster:
                    cluster[q] = cid
                    stack.append(q)
    for a in nodes:
        for b in nbrs(a):
            if b in nodes and cluster[a] == cluster[b]:
                seen.add(frozenset((a, b)))
    junction = {cluster[q] for q in nodes if deg[q] >= 3}

    def walk(start, first):
        path, prev, cur = [start, first], start, first
        seen.add(frozenset((start, first)))
        while cur not in nodes:
            nxt = [q for q in nbrs(cur) if q != prev and frozenset((cur, q)) not in seen]
            if not nxt:
                break
            seen.add(frozenset((cur, nxt[0])))
            prev, cur = cur, nxt[0]
            path.append(cur)
            if cur == start:
                break
        return path

    for n in nodes:
        for q in nbrs(n):
            if frozenset((n, q)) not in seen:
                path = walk(n, q)
                ends_joined = all(e in cluster and cluster[e] in junction for e in (path[0], path[-1]))
                paths.append((path, ends_joined))
    for q in pix:  # loops with no endpoints or junctions
        for r in nbrs(q):
            if frozenset((q, r)) not in seen:
                paths.append((walk(q, r), False))
    return paths


def _simplify(pts: np.ndarray, eps: float) -> np.ndarray:
    """Ramer-Douglas-Peucker."""
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    norm = np.hypot(*ab)
    if norm == 0:
        d = np.hypot(*(pts - a).T)
    else:
        d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / norm
    i = int(d.argmax())
    if d[i] <= eps:
        return np.array([a, b])
    return np.vstack([_simplify(pts[: i + 1], eps)[:-1], _simplify(pts[i:], eps)])


def _length(pts: np.ndarray) -> float:
    return float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) > 1 else 0.0


def extract_lines(labels: np.ndarray, k: int, px_mm: float) -> tuple[list[Line], np.ndarray]:
    """Find thin strokes per color → center lines + the pixels they cover."""
    from skimage.morphology import skeletonize

    r = max(1, int(round(THIN_MM / 2 / px_mm)))
    disk = _disk(r)
    min_len = LINE_MIN_LEN_MM / px_mm
    eps = LINE_SIMPLIFY_MM / px_mm
    line_mask = np.zeros(labels.shape, dtype=bool)
    lines: list[Line] = []
    for v in range(k):
        mask = labels == v
        if not mask.any():
            continue
        thin = mask & ~ndimage.binary_opening(mask, structure=disk)
        if thin.sum() < min_len:
            continue
        if ndimage.label(thin)[1] > LINE_MAX_PIECES:
            continue  # speckle (noise, photo texture): tracing it is slow and useless
        skel = skeletonize(thin)
        # Whole connected strokes shorter than min_len are nubs, not lines.
        comp, _ = ndimage.label(skel, structure=np.ones((3, 3)))
        comp_len = np.bincount(comp.ravel())
        kept = np.zeros_like(skel)
        for path, joined in _trace_skeleton(skel):
            pts = np.array(path, dtype=np.float64)[:, ::-1] + 0.5  # (x, y) pixel centers
            if comp_len[comp[path[0]]] < min_len:
                continue
            if _length(pts) < min_len and not joined:
                continue  # spur hanging off a stroke
            if _length(pts) < LINE_MIN_SEGMENT_MM / px_mm:
                continue  # sub-stitch connector between false junctions
            lines.append(Line(v, _simplify(pts, eps)))
            ys, xs = zip(*path)
            kept[ys, xs] = True
        if kept.any():
            line_mask |= ndimage.binary_dilation(kept, structure=disk) & thin
    return lines, line_mask


def _line_stitches(line: Line, px_mm: float, style: str) -> list[tuple[float, float]]:
    """Needle points (1/10 mm) along a line; "bold" sews each step 3 times."""
    unit = px_mm * 10
    pts = line.points * unit
    step = LINE_STITCH_MM * 10
    out = [tuple(pts[0])]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, math.ceil(np.hypot(*(b - a)) / step))
        out += [tuple(a + (b - a) * i / n) for i in range(1, n + 1)]
    if style != "bold" or len(out) < 2:
        return out
    bean = [out[0]]
    for a, b in zip(out[:-1], out[1:]):
        bean += [b, a, b]
    return bean


# --- Pipeline --------------------------------------------------------------


def prepare(data: bytes, opts: DigitizeOptions) -> Prepared:
    img = _load(data)
    # Crop to the design (non-background) so width_mm is the stitched width.
    probe = img.copy()
    probe.thumbnail((800, 800), Image.Resampling.LANCZOS)
    probe_rgba = np.asarray(probe)
    ref = _edge_color(probe_rgba)
    keep = ~_background_mask(probe_rgba, opts.background, ref)
    if keep.any():
        ys, xs = np.nonzero(keep)
        sx, sy = img.width / probe.width, img.height / probe.height
        box = (
            max(0, int((xs.min() - 1) * sx)),
            max(0, int((ys.min() - 1) * sy)),
            min(img.width, math.ceil((xs.max() + 2) * sx)),
            min(img.height, math.ceil((ys.max() + 2) * sy)),
        )
        img = img.crop(box)
    w0, h0 = img.size
    width_mm = opts.width_mm
    height_mm = width_mm * h0 / w0
    if height_mm > 300:
        raise EditError("design_too_large", "Design would be taller than 300 mm")
    px_mm = max(TARGET_PX_MM, max(width_mm, height_mm) / MAX_SIDE_PX)
    w = max(8, round(width_mm / px_mm))
    h = max(8, round(height_mm / px_mm))
    rgba = np.asarray(img.resize((w, h), Image.Resampling.LANCZOS))

    bg = _background_mask(rgba, opts.background, ref)
    fg_pixels = rgba[..., :3][~bg]
    if len(fg_pixels) < 16:
        raise EditError("empty_image", "Nothing left to stitch after removing the background")

    bg_rgb = ref if ref is not None and opts.background != "keep" and not (rgba[..., 3] < 128).any() else None
    plan = plan_colors(rgba, ~bg, px_mm, opts.colors, bg_rgb)
    palette = plan.palette
    k = len(palette)

    labels = np.full((h, w), k, dtype=np.int32)
    labels[~bg] = plan.pixel_labels
    planned = labels.copy()

    # Thin strokes become stitched lines; the fills on either side extend
    # underneath them so no bare fabric shows, and cleanup can't erode them.
    lines: list[Line] = []
    line_mask = np.zeros(labels.shape, dtype=bool)
    if opts.outlines != "off" and plan.photo_de <= PHOTO_DE:  # photos have no line art
        lines, line_mask = extract_lines(labels, k, px_mm)
        if line_mask.any() and not line_mask.all():
            _, (iy, ix) = ndimage.distance_transform_edt(line_mask, return_indices=True)
            labels = labels[iy, ix]

    # Smooth ragged edges / single-pixel noise.
    size = max(3, int(round(0.4 / px_mm)) | 1)
    labels = np.asarray(
        Image.fromarray(labels.astype(np.uint8), "L").filter(ImageFilter.ModeFilter(size)), dtype=np.int32
    )

    # Merge specks into whatever surrounds them (nearest valid pixel).
    min_px = MIN_REGION_MM2 / (px_mm * px_mm)
    unknown = np.zeros_like(labels, dtype=bool)
    specks = 0
    for v in range(k + 1):
        comp, n = ndimage.label(labels == v)
        if not n:
            continue
        sizes = np.bincount(comp.ravel())
        small = np.nonzero(sizes < min_px)[0]
        small = small[small != 0]
        if len(small):
            specks += len(small)
            unknown |= np.isin(comp, small)
    if unknown.any() and not unknown.all():
        _, (iy, ix) = ndimage.distance_transform_edt(unknown, return_indices=True)
        labels = labels[iy, ix]

    # Detail lost = design pixels whose planned thread the cleanup changed
    # (hairlines and specks that are too small to stitch get erased). Colors
    # merged on purpose (shading) are not "lost"; color fidelity is reported
    # separately as color_error.
    sel = ~bg & ~line_mask
    lost_pct = float((labels[sel] != planned[sel]).mean()) if sel.any() else 0.0

    planned_px = np.bincount(planned[planned != k].ravel(), minlength=k)
    line_px = np.bincount(planned[line_mask & (planned != k)].ravel(), minlength=k)
    line_share = line_px / np.maximum(planned_px, 1)
    return Prepared(labels, palette, px_mm, width_mm, height_mm, plan, specks, lost_pct, lines, planned, line_share)


# --- Complexity analysis ---------------------------------------------------


def _disk(r: int) -> np.ndarray:
    y, x = np.ogrid[-r : r + 1, -r : r + 1]
    return x * x + y * y <= r * r


_BROTHER = [t for t in get_thread_set() if t is not None]
_BROTHER_LAB = rgb_to_lab(np.array([[t.get_red(), t.get_green(), t.get_blue()] for t in _BROTHER]))


def _brother_name(color: np.ndarray) -> str:
    """Name of the perceptually closest standard Brother thread."""
    i = int(np.linalg.norm(_BROTHER_LAB - rgb_to_lab(color), axis=1).argmin())
    return _BROTHER[i].description


def analyze(p: Prepared, opts: DigitizeOptions) -> dict:
    k = len(p.palette)
    fg = p.labels != k
    fg_area_px = int(fg.sum())

    regions = 0
    thin_px = 0
    r = max(1, int(round(THIN_MM / 2 / p.px_mm)))
    disk = _disk(r)
    areas = []
    for v in range(k):
        mask = p.labels == v
        areas.append(int(mask.sum()))
        if not mask.any():
            continue
        _, n = ndimage.label(mask)
        regions += n
        opened = ndimage.binary_opening(mask, structure=disk)
        thin_px += int((mask & ~opened).sum())
    thin_pct = thin_px / fg_area_px if fg_area_px else 0.0

    # Building the stitches is cheap, so report real counts, not estimates.
    stitch_plan = plan_stitches(p, opts)
    commands = [s[2] for s in build_pattern(p, opts, "preview", stitch_plan).stitches]
    est_stitches = commands.count(pe.STITCH)
    trims = commands.count(pe.TRIM)
    # Image share per thread uses the planned image, so line-only colors count.
    planned = p.planned if p.planned is not None else p.labels
    shown = np.bincount(planned[planned != k].ravel(), minlength=k)
    line_colors = {ln.color for ln in p.lines}
    colors_used = sum(1 for v in range(k) if areas[v] or v in line_colors)
    line_mm = sum(_length(ln.points) for ln in p.lines) * p.px_mm
    est_minutes = max(1, round(est_stitches / STITCHES_PER_MINUTE + colors_used * 0.5 + trims * 0.05))
    photo_like = bool(p.plan.photo_de > PHOTO_DE)

    warnings: list[dict] = []
    if photo_like:
        warnings.append({"code": "photo"})
    # In auto mode, cleanup can still remove a color; report what survives.
    suggested = colors_used if opts.colors is None else p.plan.suggested
    if opts.colors and opts.colors < suggested:
        warnings.append({"code": "few_colors", "value": suggested})
    if p.lost_pct > LOST_WARN:
        warnings.append({"code": "detail_lost", "value": round(p.lost_pct * 100)})
    if thin_pct > THIN_WARN:
        warnings.append({"code": "thin_detail", "value": round(thin_pct * 100)})
    if regions > REGIONS_WARN:
        warnings.append({"code": "many_regions", "value": regions})
    if est_stitches > STITCHES_WARN:
        warnings.append({"code": "many_stitches", "value": est_stitches})
    if min(p.width_mm, p.height_mm) < SMALL_DESIGN_MM:
        warnings.append({"code": "small_design"})

    if photo_like or thin_pct > THIN_POOR or p.lost_pct > LOST_POOR:
        verdict = "poor"
    elif warnings:
        verdict = "fair"
    else:
        verdict = "good"

    hoop = next(
        (f"{a}×{b}" for a, b in HOOPS_MM if (p.width_mm <= a and p.height_mm <= b) or (p.width_mm <= b and p.height_mm <= a)),
        None,
    )

    # Region preview: thread colors, transparent background, max 600 px.
    rgba = np.zeros((*p.labels.shape, 4), dtype=np.uint8)
    rgba[fg, :3] = p.palette[p.labels[fg]]
    rgba[fg, 3] = 255
    prev = Image.fromarray(rgba, "RGBA")
    if p.lines:
        draw = ImageDraw.Draw(prev)
        width = max(1, round(LINE_PREVIEW_MM.get(opts.outlines, 0.4) / p.px_mm))
        for ln in p.lines:
            draw.line([tuple(q) for q in ln.points], fill=(*p.palette[ln.color].tolist(), 255), width=width, joint="curve")
    prev.thumbnail((600, 600), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    prev.save(buf, "PNG", optimize=True)

    total = int(shown.sum()) or 1
    order = np.argsort(shown)[::-1]
    return {
        "width_mm": round(p.width_mm, 1),
        "height_mm": round(p.height_mm, 1),
        "hoop": hoop,
        "colors_used": colors_used,
        "suggested_colors": suggested,
        "distinct_colors": p.plan.distinct,
        "auto_colors": opts.colors is None,
        "palette": [
            {
                "color": _hex(p.palette[i]),
                "thread": _brother_name(p.palette[i]),
                "area_pct": round(100 * shown[i] / total, 1),
                "line_mm": round(sum(_length(ln.points) for ln in p.lines if ln.color == i) * p.px_mm),
                "shades": p.plan.shades[i],
            }
            for i in order
            if areas[i] or i in line_colors
        ],
        "lines": len(p.lines),
        "line_mm": round(line_mm),
        "regions": regions,
        "thin_pct": round(thin_pct * 100, 1),
        "specks_merged": p.specks_merged,
        "lost_pct": round(p.lost_pct * 100, 1),
        "color_error": round(p.plan.mean_de, 1),
        "photo_like": photo_like,
        "est_stitches": est_stitches,
        "trims": trims,
        "jumps": stitch_plan.jumps,
        "jump_mm": round(stitch_plan.jump_mm),
        "exposed_jump_mm": round(stitch_plan.exposed_jump_mm),
        "est_minutes": est_minutes,
        "warnings": warnings,
        "verdict": verdict,
        "preview": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
    }


# --- Stitch generation -----------------------------------------------------


def _fill_directions(mask: np.ndarray, base: float, auto: bool) -> list[tuple[float, np.ndarray]]:
    """Split a color's area into (fill angle, mask) groups.

    Each connected shape that is clearly longer than wide (an ear, a tail, a
    leg) is filled along its long axis: rows are long, there are few
    turn-arounds, and the stitches follow the shape the way fur or a brush
    stroke would. Compact shapes keep the base angle.
    """
    if not auto or not mask.any():
        return [(base, mask)]
    comp, n = ndimage.label(mask, structure=np.ones((3, 3)))
    ys, xs = np.nonzero(mask)
    c = comp[ys, xs]
    count = np.maximum(np.bincount(c, minlength=n + 1), 1)
    dx = xs - (np.bincount(c, weights=xs, minlength=n + 1) / count)[c]
    dy = ys - (np.bincount(c, weights=ys, minlength=n + 1) / count)[c]
    sxx = np.bincount(c, weights=dx * dx, minlength=n + 1) / count
    syy = np.bincount(c, weights=dy * dy, minlength=n + 1) / count
    sxy = np.bincount(c, weights=dx * dy, minlength=n + 1) / count
    mean, diff = (sxx + syy) / 2, np.hypot((sxx - syy) / 2, sxy)
    ratio = np.sqrt((mean + diff) / np.maximum(mean - diff, 1e-6))  # length / width
    step = math.radians(ANGLE_STEP_DEG)
    axis = np.round(0.5 * np.arctan2(2 * sxy, sxx - syy) / step) * step
    theta = np.where(ratio >= ELONGATED, axis, base)
    per_pixel = theta[comp]
    return [(float(a), mask & (per_pixel == a)) for a in np.unique(theta[1:])]


def _runs(mask: np.ndarray, spacing_px: float, theta: float) -> list[tuple[int, float, float]]:
    """Intersect the mask with parallel scan lines → (row, u_start, u_end)."""
    ys, xs = np.nonzero(mask)
    x = xs + 0.5
    y = ys + 0.5
    cos, sin = math.cos(theta), math.sin(theta)
    u = x * cos + y * sin
    v = -x * sin + y * cos
    row = np.round(v / spacing_px).astype(np.int64)
    keep = np.abs(v - row * spacing_px) <= 0.6
    u, row = u[keep], row[keep]
    if not len(u):
        return []
    order = np.lexsort((u, row))
    u, row = u[order], row[order]
    split = np.nonzero((np.diff(row) != 0) | (np.diff(u) > 2.0))[0] + 1
    starts = np.concatenate([[0], split])
    ends = np.concatenate([split, [len(u)]]) - 1
    return [(int(row[s]), float(u[s]) - 0.5, float(u[e]) + 0.5) for s, e in zip(starts, ends)]


def _sections(runs: list[tuple[int, float, float]]) -> list[list[tuple[int, float, float]]]:
    """Group runs into chains of overlapping runs on consecutive rows."""
    by_row: dict[int, list[tuple[int, float, float]]] = {}
    for run in runs:
        by_row.setdefault(run[0], []).append(run)
    sections: list[list[tuple[int, float, float]]] = []
    prev_rows: list[tuple[tuple[int, float, float], int]] = []  # (run, section index)
    prev_row_id = None
    for row_id in sorted(by_row):
        cur = by_row[row_id]
        links: dict[int, list[int]] = {}  # prev idx -> cur idxs
        preds: dict[int, list[int]] = {}
        if prev_row_id is not None and row_id == prev_row_id + 1:
            for pi, (pr, _) in enumerate(prev_rows):
                for ci, cr in enumerate(cur):
                    if pr[1] < cr[2] and cr[1] < pr[2]:
                        links.setdefault(pi, []).append(ci)
                        preds.setdefault(ci, []).append(pi)
        next_rows = []
        for ci, cr in enumerate(cur):
            p = preds.get(ci, [])
            if len(p) == 1 and len(links[p[0]]) == 1:
                si = prev_rows[p[0]][1]
                sections[si].append(cr)
            else:
                sections.append([cr])
                si = len(sections) - 1
            next_rows.append((cr, si))
        prev_rows, prev_row_id = next_rows, row_id
    return sections


def _section_path(
    section, spacing_px: float, theta: float, px_mm: float, extend_px: float = 0.0
) -> list[tuple[float, float]]:
    """Needle points (in 1/10 mm) for one section, sewn back and forth.
    Every row is lengthened by `extend_px` at both ends (pull compensation)."""
    L = STITCH_MM / px_mm
    min_gap = MIN_STITCH_MM / px_mm
    cos, sin = math.cos(theta), math.sin(theta)
    unit = px_mm * 10
    pts: list[tuple[float, float]] = []
    link = max(spacing_px, 1.0 / px_mm)  # longest row-to-row step taken directly
    last: tuple[float, float] | None = None  # (u, v) where the previous row ended
    i = -1
    for row, u0, u1 in section:
        if u1 - u0 < min_gap * 0.6:
            continue
        u0, u1 = u0 - extend_px, u1 + extend_px
        i += 1
        offset = (row % 3) / 3 * L  # brick (tatami) stagger
        k0 = math.ceil((u0 + min_gap - offset) / L)
        k1 = math.floor((u1 - min_gap - offset) / L)
        us = [u0] + [k * L + offset for k in range(k0, k1 + 1)] + [u1]
        if i % 2:
            us.reverse()
        v = row * spacing_px
        if last is not None and abs(us[0] - last[0]) > link:
            # The two rows end far apart (the edge runs almost along them).
            # Cross over where both rows exist, not diagonally past the edge.
            inner = min(us[0], last[0]) if us[0] > us[-1] else max(us[0], last[0])
            us = [last[0], inner, inner] + us
            vs = [last[1], last[1], v] + [v] * (len(us) - 3)
        else:
            vs = [v] * len(us)
        for uu, vv in zip(us, vs):
            pts.append(((uu * cos - vv * sin) * unit, (uu * sin + vv * cos) * unit))
        last = (us[-1], v)
    return pts


def _add_run(pattern: pe.EmbPattern, run: list[routing.Segment]) -> None:
    """Sew a run of segments without lifting the needle: long moves are split
    to each segment's stitch length, and only the two ends get lock stitches."""
    pts: list[tuple[float, float]] = []
    for seg, max_len in run:
        for x, y in seg:
            if not pts:
                pts.append((x, y))
                continue
            px, py = pts[-1]
            dist = math.hypot(x - px, y - py)
            if dist < 1:
                continue
            steps = max(1, math.ceil(dist / max_len))
            pts += [(px + (x - px) * s / steps, py + (y - py) * s / steps) for s in range(1, steps + 1)]
    if not pts:
        return

    def lock(at: tuple[float, float], toward: tuple[float, float]) -> None:
        dx, dy = toward[0] - at[0], toward[1] - at[1]
        d = math.hypot(dx, dy) or 1
        pattern.add_stitch_absolute(pe.STITCH, at[0] + dx / d * LOCK_MM * 10, at[1] + dy / d * LOCK_MM * 10)
        pattern.add_stitch_absolute(pe.STITCH, *at)

    pattern.add_stitch_absolute(pe.STITCH, *pts[0])
    if len(pts) > 1:
        lock(pts[0], pts[1])  # tie in
    for q in pts[1:]:
        pattern.add_stitch_absolute(pe.STITCH, *q)
    if len(pts) > 1:
        lock(pts[-1], pts[-2])  # tie off


@dataclass
class StitchPlan:
    blocks: list[tuple[int, list[list[routing.Segment]]]]  # (color, runs) in sewing order
    jumps: int = 0  # needle moves without sewing, within a color
    jump_mm: float = 0.0
    exposed_jump_mm: float = 0.0  # jump thread nothing later covers: cut it by hand


def _fill_pieces(p: Prepared, v: int, opts: DigitizeOptions) -> tuple[list[Piece], np.ndarray]:
    """Underlay and fill sections of one color, plus a map of which fill
    section covers each pixel."""
    h, w = p.labels.shape
    sec_img = Image.new("I", (w, h), 0)
    draw = ImageDraw.Draw(sec_img)
    spacing_px = opts.spacing_mm / p.px_mm
    width = math.ceil(spacing_px) + 1
    mask = p.labels == v
    inset = None
    if opts.underlay and mask.any():
        inset = ndimage.binary_erosion(mask, iterations=max(1, round(UNDERLAY_INSET_MM / p.px_mm)))
    underlay: list[Piece] = []
    fill: list[Piece] = []
    for theta, part in _fill_directions(mask, math.radians(opts.angle), opts.direction == "auto"):
        if inset is not None:
            cross, gap = theta + math.pi / 2, UNDERLAY_SPACING_MM / p.px_mm
            for sec in _sections(_runs(part & inset, gap, cross)):
                if len(path := _section_path(sec, gap, cross, p.px_mm)) > 1:
                    underlay.append(Piece(path, STITCH_MM * 10, layer=0))
        cos, sin = math.cos(theta), math.sin(theta)
        for sec in _sections(_runs(part, spacing_px, theta)):
            path = _section_path(sec, spacing_px, theta, p.px_mm, PULL_COMP_MM / p.px_mm)
            if not path:
                continue
            sid = len(fill) + 1
            for row, u0, u1 in sec:
                y = row * spacing_px
                draw.line(
                    [(u0 * cos - y * sin, u0 * sin + y * cos), (u1 * cos - y * sin, u1 * sin + y * cos)],
                    fill=sid,
                    width=width,
                )
            fill.append(Piece(path, STITCH_MM * 10, sid, layer=1))
    return underlay + fill, np.asarray(sec_img)


def _line_pieces(lines: list[Line], px_mm: float, style: str) -> list[Piece]:
    """Outline strokes of one color, chained through their junctions."""
    pieces = []
    for chain in routing.chain_lines([ln.points for ln in lines], px_mm):
        pts: list[tuple[float, float]] = []
        for idx, rev, retrace in chain:
            ln = lines[idx]
            stroke = Line(ln.color, ln.points[::-1] if rev else ln.points)
            # Walking back along a stroke to reach the next one is a plain run.
            pts += _line_stitches(stroke, px_mm, "fine" if retrace else style)
        if len(pts) > 1:
            pieces.append(Piece(pts, LINE_STITCH_MM * 10 + 1, layer=2))
    return pieces


@dataclass
class _Unit:
    """Part of one color that is sewn in one go, with a first routing of it."""

    color: int
    has_fill: bool
    has_lines: bool
    router: routing.ColorRouter
    pieces: list[Piece]
    plan: routing.ColorPlan
    over: np.ndarray  # pixels of its jump threads per label they cross
    own_exposed: int


def plan_stitches(p: Prepared, opts: DigitizeOptions) -> StitchPlan:
    """Decide the sewing order and the needle's route (see routing.py)."""
    k = len(p.palette)
    h, w = p.labels.shape
    share = p.line_share if p.line_share is not None else np.zeros(k)
    # Line-art colors (mostly strokes) are sewn last, on top of every fill.
    on_top = {ln.color for ln in p.lines if share[ln.color] >= LINE_ART_SHARE}
    area = np.bincount(p.labels.ravel(), minlength=k + 1)

    fills: dict[int, tuple[list[Piece], np.ndarray]] = {}
    lines: dict[int, tuple[list[Piece], np.ndarray]] = {}
    under = np.zeros((k, k + 1), dtype=np.int64)  # under[c][d]: c's strokes lying on d's fill
    for v in range(k):
        pieces, sec_map = _fill_pieces(p, v, opts)
        if pieces:
            fills[v] = (pieces, sec_map)
        own = [ln for ln in p.lines if ln.color == v]
        if own and (pieces := _line_pieces(own, p.px_mm, opts.outlines)):
            img = Image.new("1", (w, h), 0)
            draw = ImageDraw.Draw(img)
            for ln in own:
                draw.line([tuple(q) for q in ln.points], fill=1, width=3)
            strokes = np.asarray(img)
            lines[v] = (pieces, strokes)
            under[v] = np.bincount(p.labels[strokes], minlength=k + 1)
            under[v, v] = 0

    cache: dict[tuple[int, bool, bool], _Unit] = {}

    def unit(v: int, fill: bool, line: bool) -> _Unit:
        """Color v's fill, its strokes, or both, routed on their own."""
        if (v, fill, line) not in cache:
            pieces = (fills[v][0] if fill else []) + (lines[v][0] if line else [])
            router = routing.ColorRouter(
                p.labels, v, p.px_mm, k + 1, fills[v][1] if fill else None, lines[v][1] if line else None
            )
            plan = router.plan(pieces)
            over = sum((j.over for j in plan.jumps), np.zeros(k + 1, dtype=np.int64))
            cache[(v, fill, line)] = _Unit(
                v, fill, line, router, pieces, plan, over, sum(j.own_exposed for j in plan.jumps)
            )
        return cache[(v, fill, line)]

    def price(u: _Unit, before: _Unit) -> float:
        """Visible damage (mm) from sewing `before` ahead of u."""
        px = 0.0
        if before.has_fill:  # u's jump threads across it are never covered
            px += u.over[before.color]
        if before.has_lines and u.has_fill:  # u's fill buries its strokes
            px += under[before.color, u.color] * routing.BURY_WEIGHT
        return float(px) * p.px_mm

    def arrange(split: frozenset[int]) -> tuple[float, list[_Unit]]:
        """Best order when the colors in `split` sew their strokes in a
        separate late pass, and how much loose thread it leaves visible."""
        early = [unit(v, v in fills, v in lines and v not in split) for v in range(k) if v not in on_top and v in fills]
        late = [unit(v, v in fills, v in lines) for v in sorted(on_top) if v in fills or v in lines]
        late += [unit(v, False, True) for v in range(k) if v in lines and v not in on_top and (v in split or v not in fills)]
        areas = {id(u): int(area[u.color]) if u.has_fill else 0 for u in early + late}
        total = routing.THREAD_CHANGE_MM * len(split)
        order: list[_Unit] = []
        for group in (early, late):
            by_id = {id(u): u for u in group}
            keys, cost = routing.order_units(list(by_id), lambda a, b: price(by_id[a], by_id[b]), areas)
            order += [by_id[i] for i in keys]
            total += cost
        total += sum(price(u, e) for u in late for e in early)
        total += sum(u.over[k] + u.own_exposed for u in order) * p.px_mm  # across bare fabric / own fill
        return total, order

    # A fill color's few strokes are normally sewn with its fill (one thread
    # change). But they must then wait for every fill they lie on, which can
    # leave that color's jump threads uncovered. Sewing the strokes in a
    # separate late pass costs a thread change; do it where it pays off.
    split: frozenset[int] = frozenset()
    best, order = arrange(split)
    for v in sorted(lines):
        if v in fills and v not in on_top:
            cost, candidate = arrange(split | {v})
            if cost < best:
                split, best, order = split | {v}, cost, candidate

    # With the order known, a jump can become a walk underneath the colors
    # that are sewn later.
    out = StitchPlan([])
    for i, u in enumerate(order):
        plan = u.plan
        later = [w.color for w in order[i + 1 :] if w.has_fill and w.color != u.color]
        if later and 0 < len(plan.jumps) <= routing.REROUTE_MAX_JUMPS:
            plan = u.router.plan(u.pieces, np.isin(p.labels, later))
        out.blocks.append((u.color, plan.runs))
        earlier = {w.color for w in order[:i] if w.has_fill and w.color != u.color}
        for j in plan.jumps:
            out.jumps += 1
            out.jump_mm += j.length() / 10
            # Visible where it crosses bare fabric, or anything already sewn.
            exposed = int(j.over[k]) + sum(int(j.over[d]) for d in earlier) + j.own_exposed
            out.exposed_jump_mm += min(exposed * p.px_mm, j.length() / 10)
    return out


def build_pattern(p: Prepared, opts: DigitizeOptions, name: str, plan: StitchPlan | None = None) -> pe.EmbPattern:
    plan = plan or plan_stitches(p, opts)
    pattern = pe.EmbPattern()
    pattern.extras["name"] = name
    pattern.extras["Name"] = name
    pos: tuple[float, float] | None = None
    current: int | None = None

    for v, runs in plan.blocks:
        runs = [run for run in runs if run]
        if not runs:
            continue
        if v != current:
            if current is not None:
                pattern.add_stitch_relative(pe.TRIM)
                pattern.add_stitch_relative(pe.COLOR_CHANGE)
            thread = pe.EmbThread()
            thread.set_hex_color(_hex(p.palette[v]))
            thread.description = _brother_name(p.palette[v])
            thread.brand = "Brother"
            pattern.add_thread(thread)
            current = v

        for run in runs:
            start = run[0][0][0]
            if pos is None:
                pattern.add_stitch_absolute(pe.JUMP, *start)
            elif math.dist(pos, start) > 10:  # > 1 mm: travel without sewing
                if math.dist(pos, start) > TRIM_MM * 10:
                    pattern.add_stitch_relative(pe.TRIM)
                pattern.add_stitch_absolute(pe.JUMP, *start)
            _add_run(pattern, run)
            pos = run[-1][0][-1]

    if pos is None:
        raise EditError("empty_image", "Nothing left to stitch")
    pattern.add_stitch_relative(pe.TRIM)
    pattern.add_stitch_relative(pe.END)
    # Integer coordinates, as the machine formats expect.
    for s in pattern.stitches:
        s[0], s[1] = round(s[0]), round(s[1])
    return pattern
