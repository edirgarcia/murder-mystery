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
   sections that can be sewn continuously, sections are joined with jumps or
   trims, and each section is tied in/off with lock stitches.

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

from .editor import EditError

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
    commands = [s[2] for s in build_pattern(p, opts, "preview").stitches]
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
        "est_minutes": est_minutes,
        "warnings": warnings,
        "verdict": verdict,
        "preview": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
    }


# --- Stitch generation -----------------------------------------------------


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


def _section_path(section, spacing_px: float, theta: float, px_mm: float) -> list[tuple[float, float]]:
    """Needle points (in 1/10 mm) for one section, sewn back and forth."""
    L = STITCH_MM / px_mm
    min_gap = MIN_STITCH_MM / px_mm
    cos, sin = math.cos(theta), math.sin(theta)
    unit = px_mm * 10
    pts: list[tuple[float, float]] = []
    i = -1
    for row, u0, u1 in section:
        if u1 - u0 < min_gap * 0.6:
            continue
        i += 1
        offset = (row % 3) / 3 * L  # brick (tatami) stagger
        k0 = math.ceil((u0 + min_gap - offset) / L)
        k1 = math.floor((u1 - min_gap - offset) / L)
        us = [u0] + [k * L + offset for k in range(k0, k1 + 1)] + [u1]
        if i % 2:
            us.reverse()
        v = row * spacing_px
        for uu in us:
            pts.append(((uu * cos - v * sin) * unit, (uu * sin + v * cos) * unit))
    return pts


def _add_path(pattern: pe.EmbPattern, pts: list[tuple[float, float]], max_len: float) -> None:
    """Stitch along pts, splitting long moves and locking both ends."""
    if not pts:
        return
    x0, y0 = pts[0]
    pattern.add_stitch_absolute(pe.STITCH, x0, y0)
    if len(pts) > 1:
        # Tie in: tiny back-and-forth toward the next point.
        dx, dy = pts[1][0] - x0, pts[1][1] - y0
        d = math.hypot(dx, dy) or 1
        lx, ly = x0 + dx / d * LOCK_MM * 10, y0 + dy / d * LOCK_MM * 10
        pattern.add_stitch_absolute(pe.STITCH, lx, ly)
        pattern.add_stitch_absolute(pe.STITCH, x0, y0)
    px, py = x0, y0
    for x, y in pts[1:]:
        dist = math.hypot(x - px, y - py)
        if dist < 1:
            continue
        steps = max(1, math.ceil(dist / max_len))
        for s in range(1, steps + 1):
            pattern.add_stitch_absolute(pe.STITCH, px + (x - px) * s / steps, py + (y - py) * s / steps)
        px, py = x, y
    if len(pts) > 1:
        # Tie off.
        bx, by = pts[-2]
        dx, dy = bx - px, by - py
        d = math.hypot(dx, dy) or 1
        pattern.add_stitch_absolute(pe.STITCH, px + dx / d * LOCK_MM * 10, py + dy / d * LOCK_MM * 10)
        pattern.add_stitch_absolute(pe.STITCH, px, py)


def build_pattern(p: Prepared, opts: DigitizeOptions, name: str) -> pe.EmbPattern:
    k = len(p.palette)
    theta = math.radians(opts.angle)
    spacing_px = opts.spacing_mm / p.px_mm

    # Blocks of (color, paths, max stitch length): fills first (big areas
    # first, details on top), then lines on top of everything.
    blocks: list[tuple[int, list[list[tuple[float, float]]], float]] = []
    share = p.line_share if p.line_share is not None else np.zeros(k)
    on_top = {ln.color for ln in p.lines if share[ln.color] >= LINE_ART_SHARE}
    areas = [(int((p.labels == v).sum()), v) for v in range(k)]
    for area, v in sorted(areas, reverse=True):
        if not area and not any(ln.color == v for ln in p.lines):
            continue
        paths = [
            path
            for sec in _sections(_runs(p.labels == v, spacing_px, theta))
            if (path := _section_path(sec, spacing_px, theta, p.px_mm))
        ]
        if paths:
            blocks.append((v, paths, STITCH_MM * 10))
        if v not in on_top:
            # A fill color's few thin strokes: sew right after its fill, same thread.
            own = [_line_stitches(ln, p.px_mm, opts.outlines) for ln in p.lines if ln.color == v]
            if own := [q for q in own if len(q) > 1]:
                blocks.append((v, own, LINE_STITCH_MM * 10 + 1))
    # Line-art colors (outlines) go last, on top of every fill.
    line_colors = sorted(on_top)
    if blocks and blocks[-1][0] in line_colors:  # continue in the same thread
        line_colors.remove(blocks[-1][0])
        line_colors.insert(0, blocks[-1][0])
    for v in line_colors:
        paths = [_line_stitches(ln, p.px_mm, opts.outlines) for ln in p.lines if ln.color == v]
        blocks.append((v, [q for q in paths if len(q) > 1], LINE_STITCH_MM * 10 + 1))

    pattern = pe.EmbPattern()
    pattern.extras["name"] = name
    pattern.extras["Name"] = name
    pos: tuple[float, float] | None = None
    current: int | None = None

    for v, paths, max_len in blocks:
        if not paths:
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

        # Greedy nearest-neighbor ordering; a path may be sewn in reverse.
        remaining = list(paths)
        while remaining:
            if pos is None:
                best, rev = 0, False
            else:
                best, rev, best_d = 0, False, math.inf
                for i, path in enumerate(remaining):
                    for r, end in ((False, path[0]), (True, path[-1])):
                        d = (end[0] - pos[0]) ** 2 + (end[1] - pos[1]) ** 2
                        if d < best_d:
                            best, rev, best_d = i, r, d
            path = remaining.pop(best)
            if rev:
                path = path[::-1]
            start = path[0]
            if pos is None:
                pattern.add_stitch_absolute(pe.JUMP, *start)
            elif math.dist(pos, start) > 10:  # > 1 mm: travel without sewing
                if math.dist(pos, start) > TRIM_MM * 10:
                    pattern.add_stitch_relative(pe.TRIM)
                pattern.add_stitch_absolute(pe.JUMP, *start)
            _add_path(pattern, path, max_len)
            pos = path[-1]

    if pos is None:
        raise EditError("empty_image", "Nothing left to stitch")
    pattern.add_stitch_relative(pe.TRIM)
    pattern.add_stitch_relative(pe.END)
    # Integer coordinates, as the machine formats expect.
    for s in pattern.stitches:
        s[0], s[1] = round(s[0]), round(s[1])
    return pattern
