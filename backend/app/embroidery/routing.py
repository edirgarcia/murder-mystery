"""Stitch routing: what order things are sewn in, and how the needle gets
from one piece to the next.

Every time the needle moves without sewing (a jump) it drags a thread across
the design that has to be cut by hand unless something later is sewn over it.
So routing works to (a) avoid jumps and (b) hide the ones that remain:

* Within one color, pieces of the same connected shape are joined by a
  running stitch that walks through the shape (``ColorRouter.travel``). It
  prefers parts that are not filled yet, so the fill hides it, but walking
  over finished fill of the same thread is still better than a jump.
* Outline strokes that meet at junctions are sewn as one continuous path,
  re-tracing a stroke where the drawing has no single-stroke route
  (``chain_lines``).
* Between separate shapes of a color, the needle walks under areas that a
  later color will cover, when such a route exists. Otherwise it walks to
  the point of its shape nearest the next one and jumps only the gap.
* Colors are ordered so the remaining jump threads lie, as far as possible,
  under fills sewn afterwards, and so no fill buries another color's outline
  strokes (``order_units``).

Geometry: needle points are in 1/10 mm ("units"); masks are pixel grids.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

TRAVEL_STITCH_MM = 2.5  # running-stitch length when walking between pieces
DIRECT_MM = 1.0  # pieces closer than this are joined by a single stitch
SNAP_MM = 1.5  # how far a piece's end may be from the shape it belongs to
SEWN_COST = 3.0  # walking over finished fill vs. under fill still to come (1.0)
LATER_COST = 2.0  # walking under another color that is sewn later
DETOUR_FACTOR = 3.0  # a walk between shapes may be this much longer than the jump...
DETOUR_EXTRA_MM = 10.0  # ...plus this, before jumping is the better choice
TOUR_SAMPLES = 150  # outline points per shape used to estimate gaps between shapes
TOUR_EXACT_MAX = 40  # more shapes than this in one color: order them by their centers
REROUTE_MAX_JUMPS = 150  # a color with more jumps is speckle: don't search for walks under later colors
HOP_SAVING_MM = 3.0  # walk to a shape's edge first if it shortens the jump this much
INVERSION_MM = 1.0  # exposed thread worth sewing a small color before a bigger one
BURY_WEIGHT = 100.0  # a mm of buried outline costs as much as this many mm of loose thread
THREAD_CHANGE_MM = 60.0  # loose thread an extra thread change must save to be worth it
JUNCTION_MM = 0.5  # stroke ends closer than this meet at one junction

Point = tuple[float, float]
Segment = tuple[list[Point], float]  # needle points + longest allowed stitch


@dataclass
class Piece:
    """Something sewn in one go: a fill section or a chain of outline strokes."""

    pts: list[Point]
    max_len: float
    section: int = 0  # id in the section map (fills only); 0 = none
    layer: int = 1  # within a shape, lower layers are sewn first: underlay, fill, strokes


@dataclass
class Jump:
    """A move without sewing, and what the loose thread lies across."""

    a: Point
    b: Point
    over: np.ndarray  # pixels crossed per label (other colors..., background last)
    own_exposed: int  # pixels over this color's fill that was already sewn

    def length(self) -> float:
        return math.dist(self.a, self.b)


@dataclass
class ColorPlan:
    runs: list[list[Segment]] = field(default_factory=list)  # each run is sewn without a jump
    jumps: list[Jump] = field(default_factory=list)


def _simplify(pts: np.ndarray, eps: float) -> np.ndarray:
    """Ramer-Douglas-Peucker, iterative (routes can be thousands of pixels long)."""
    if len(pts) < 3:
        return pts
    keep = np.zeros(len(pts), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, ab = pts[i], pts[j] - pts[i]
        norm = np.hypot(*ab)
        seg = pts[i + 1 : j]
        if norm == 0:
            d = np.hypot(*(seg - a).T)
        else:
            d = np.abs(ab[0] * (seg[:, 1] - a[1]) - ab[1] * (seg[:, 0] - a[0])) / norm
        m = int(d.argmax())
        if d[m] > eps:
            keep[i + 1 + m] = True
            stack += [(i, i + 1 + m), (i + 1 + m, j)]
    return pts[keep]


class ColorRouter:
    """Plans the sewing order and the walks between pieces for one color."""

    def __init__(
        self,
        labels: np.ndarray,
        color: int,
        px_mm: float,
        n_labels: int,
        sec_map: np.ndarray | None = None,
        strokes: np.ndarray | None = None,
    ):
        """``sec_map``: which fill section covers each pixel. ``strokes``:
        pixels under this color's outline strokes, which the needle may walk
        along like the color's own fill (they are sewn in this thread anyway)."""
        self.labels = labels
        self.color = color
        self.px_mm = px_mm
        self.unit = px_mm * 10  # units per pixel
        self.mask = labels == color
        if strokes is not None:
            self.mask = self.mask | strokes
        self._trees: dict[int, cKDTree] = {}
        self._closest: dict[tuple[int, int], tuple[Point, Point]] = {}
        self.comp, n = ndimage.label(self.mask, structure=np.ones((3, 3)))
        self.boxes = ndimage.find_objects(self.comp)
        self.sec_map = sec_map if sec_map is not None else np.zeros(labels.shape, dtype=np.int32)
        self.n_labels = n_labels  # thread colors + 1 (background is the last label)

    # --- pixel helpers ---

    def _px(self, pt: Point) -> tuple[int, int]:
        h, w = self.mask.shape
        return (min(h - 1, max(0, int(pt[1] / self.unit))), min(w - 1, max(0, int(pt[0] / self.unit))))

    def _snap(self, pt: Point, allowed: np.ndarray) -> tuple[int, int] | None:
        """Nearest allowed pixel within SNAP_MM of a needle point."""
        y, x = self._px(pt)
        if allowed[y, x]:
            return y, x
        r = max(2, int(round(SNAP_MM / self.px_mm)))
        y0, x0 = max(0, y - r), max(0, x - r)
        ys, xs = np.nonzero(allowed[y0 : y + r + 1, x0 : x + r + 1])
        if not len(ys):
            return None
        d = (ys + y0 - y) ** 2 + (xs + x0 - x) ** 2
        i = int(d.argmin())
        return (int(ys[i]) + y0, int(xs[i]) + x0) if d[i] <= r * r else None

    def _samples(self, a: Point, b: Point) -> tuple[np.ndarray, np.ndarray]:
        """Pixels along the straight segment a→b, about one per pixel of length."""
        n = max(2, int(math.dist(a, b) / self.unit) + 1)
        t = np.linspace(0.0, 1.0, n)
        h, w = self.mask.shape
        ys = np.clip(((a[1] + (b[1] - a[1]) * t) / self.unit).astype(int), 0, h - 1)
        xs = np.clip(((a[0] + (b[0] - a[0]) * t) / self.unit).astype(int), 0, w - 1)
        return ys, xs

    def component_of(self, piece: Piece) -> int:
        """Connected shape of this color a piece belongs to (0 = none)."""
        for pt in (piece.pts[0], piece.pts[-1], piece.pts[len(piece.pts) // 2]):
            q = self._snap(pt, self.mask)
            if q is not None:
                return int(self.comp[q])
        return 0

    def _edge_tree(self, c: int) -> cKDTree:
        """Boundary pixels (y, x) of shape c."""
        if c not in self._trees:
            sy, sx = self.boxes[c - 1]
            shape = self.comp[sy, sx] == c
            edge = shape & ~ndimage.binary_erosion(shape)
            ys, xs = np.nonzero(edge)
            self._trees[c] = cKDTree(np.column_stack([ys + sy.start, xs + sx.start]))
        return self._trees[c]

    def closest_points(self, ca: int, cb: int) -> tuple[Point, Point]:
        """Where shapes ca and cb come nearest to each other: (point on ca, point on cb)."""
        if (ca, cb) not in self._closest:
            ta, tb = self._edge_tree(ca), self._edge_tree(cb)
            d, j = tb.query(ta.data)
            i = int(d.argmin())
            (ya, xa), (yb, xb) = ta.data[i], tb.data[int(j[i])]
            a = ((xa + 0.5) * self.unit, (ya + 0.5) * self.unit)
            b = ((xb + 0.5) * self.unit, (yb + 0.5) * self.unit)
            self._closest[(ca, cb)], self._closest[(cb, ca)] = (a, b), (b, a)
        return self._closest[(ca, cb)]

    # --- walking ---

    def travel(self, a: Point, b: Point, sewn: np.ndarray, extra: np.ndarray | None) -> list[Point] | None:
        """Needle points for a walk from a to b that stays on this color (and,
        if given, on ``extra``: areas a later color will cover). None if there
        is no such route, or only an unreasonably long one."""
        allowed = self.mask if extra is None else self.mask | extra
        pa, pb = self._snap(a, allowed), self._snap(b, allowed)
        if pa is None or pb is None:
            return None
        ys, xs = self._samples(a, b)
        inside = allowed[ys, xs]
        inside[[0, -1]] = True  # the ends were snapped, they may sit just off the edge
        if inside.all():
            return [a, b]

        from skimage.graph import MCP_Geometric

        h, w = self.mask.shape
        dist_px = math.dist(pa, pb)
        same_shape = self.comp[pa] and self.comp[pa] == self.comp[pb]
        pads = [max(40, int(0.75 * dist_px)), int(3 * dist_px) + 120]
        windows = [
            (max(0, min(pa[0], pb[0]) - pad), min(h, max(pa[0], pb[0]) + pad + 1),
             max(0, min(pa[1], pb[1]) - pad), min(w, max(pa[1], pb[1]) + pad + 1))
            for pad in pads
        ]
        if same_shape:  # a route certainly exists inside the shape's own box
            sy, sx = self.boxes[self.comp[pa] - 1]
            windows.append((sy.start, sy.stop, sx.start, sx.stop))
        for y0, y1, x0, x1 in windows:
            own = self.mask[y0:y1, x0:x1]
            costs = np.where(sewn[self.sec_map[y0:y1, x0:x1]], SEWN_COST, 1.0)
            costs[~own] = -1.0  # impassable
            if extra is not None:
                costs[extra[y0:y1, x0:x1] & ~own] = LATER_COST
            start, end = (pa[0] - y0, pa[1] - x0), (pb[0] - y0, pb[1] - x0)
            costs[start] = costs[end] = 1.0
            mcp = MCP_Geometric(costs, fully_connected=True)
            mcp.find_costs([start], [end])
            try:
                path = mcp.traceback(end)
            except ValueError:
                continue
            px = np.array(path, dtype=np.float64) + [y0, x0]
            px = _simplify(px, 0.75)
            pts = [((x + 0.5) * self.unit, (y + 0.5) * self.unit) for y, x in px]
            pts[0], pts[-1] = a, b
            length = sum(math.dist(p, q) for p, q in zip(pts[:-1], pts[1:]))
            limit = DETOUR_FACTOR * math.dist(a, b) + DETOUR_EXTRA_MM * 10
            if not same_shape and length > limit:
                return None
            return pts
        return None

    def _jump(self, a: Point, b: Point, sewn: np.ndarray) -> Jump:
        ys, xs = self._samples(a, b)
        lab = self.labels[ys, xs]
        own = lab == self.color
        over = np.bincount(lab[~own], minlength=self.n_labels)
        return Jump(a, b, over, int(sewn[self.sec_map[ys, xs]][own].sum()))

    # --- ordering ---

    def _shape_tour(self, comp: np.ndarray, pieces: list[Piece], first: int) -> list[int]:
        """Order to visit the shapes in, starting with shape `first`, keeping
        consecutive shapes close together.

        The needle walks to a shape's edge before it jumps, so what matters is
        the gap between outlines. With few shapes the gaps are measured and
        the nearest-neighbor tour is refined (2-opt). With very many (noisy or
        photo-like images) that is too slow, and centers stand in for outlines.
        """
        ids = [int(c) for c in dict.fromkeys(comp.tolist())]
        n = len(ids)
        if n <= 2:
            return [first] + [c for c in ids if c != first]

        def points(c: int) -> np.ndarray:  # (y, x) pixels
            if c > 0:
                return self._edge_tree(c).data
            return np.array(pieces[-c - 1].pts)[:, ::-1] / self.unit  # a piece on no shape

        if n > TOUR_EXACT_MAX:
            centers = np.array([points(c).mean(axis=0) if c < 0 else self._center(c) for c in ids])
            todo = np.ones(n, dtype=bool)
            tour = [ids.index(first)]
            todo[tour[0]] = False
            while todo.any():
                d = np.where(todo, ((centers - centers[tour[-1]]) ** 2).sum(axis=1), np.inf)
                tour.append(int(d.argmin()))
                todo[tour[-1]] = False
            return [ids[i] for i in tour]

        samples = [pts[:: max(1, len(pts) // TOUR_SAMPLES)] for pts in map(points, ids)]
        trees = [cKDTree(pts) for pts in samples]
        gap = np.zeros((n, n))
        for i in range(n):
            for j in range(i + 1, n):
                gap[i, j] = gap[j, i] = trees[j].query(samples[i])[0].min()

        tour = [ids.index(first)]
        rest = set(range(n)) - {tour[0]}
        while rest:
            nxt = min(rest, key=lambda j: gap[tour[-1], j])
            tour.append(nxt)
            rest.remove(nxt)
        improved = True
        while improved:  # 2-opt on an open path whose first stop is fixed
            improved = False
            for i in range(1, n - 1):
                for j in range(i + 1, n):
                    before = gap[tour[i - 1], tour[i]] + (gap[tour[j], tour[j + 1]] if j + 1 < n else 0)
                    after = gap[tour[i - 1], tour[j]] + (gap[tour[i], tour[j + 1]] if j + 1 < n else 0)
                    if after < before - 1e-9:
                        tour[i : j + 1] = tour[i : j + 1][::-1]
                        improved = True
        return [ids[i] for i in tour]

    def _center(self, c: int) -> np.ndarray:
        sy, sx = self.boxes[c - 1]
        return np.array([(sy.start + sy.stop) / 2, (sx.start + sx.stop) / 2])

    def plan(self, pieces: list[Piece], extra: np.ndarray | None = None) -> ColorPlan:
        """Order the pieces and join them.

        Shapes are visited one after another along a short tour, and each is
        finished before the needle leaves it. Inside a shape the next piece is
        always the nearest one, reached by walking through the shape.
        ``extra`` marks areas a later color will cover: the needle may walk
        under those to get from one shape to the next.
        """
        plan = ColorPlan()
        if not pieces:
            return plan
        comp = np.array([self.component_of(p) or -(i + 1) for i, p in enumerate(pieces)])
        starts = np.array([p.pts[0] for p in pieces])
        ends = np.array([p.pts[-1] for p in pieces])
        layer = np.array([p.layer for p in pieces])
        left = np.ones(len(pieces), dtype=bool)
        # sewn[section id]; id 0 (no section) counts as sewn: nothing will cover it.
        sewn = np.zeros(int(self.sec_map.max()) + 1, dtype=bool)
        sewn[0] = True
        direct, step = DIRECT_MM * 10, TRAVEL_STITCH_MM * 10
        run: list[Segment] = []

        def nearest(cand: np.ndarray, to: Point) -> tuple[int, bool]:
            """Nearest piece among `cand`, and whether to sew it backwards."""
            ds = np.where(cand, ((starts - to) ** 2).sum(axis=1), np.inf)
            de = np.where(cand, ((ends - to) ** 2).sum(axis=1), np.inf)
            return (int(ds.argmin()), False) if ds.min() <= de.min() else (int(de.argmin()), True)

        def start_of(i: int, rev: bool) -> Point:
            return pieces[i].pts[-1] if rev else pieces[i].pts[0]

        def jump(a: Point, b: Point) -> None:
            nonlocal run
            plan.jumps.append(self._jump(a, b, sewn))
            plan.runs.append(run)
            run = []

        def sew(i: int, rev: bool) -> Point:
            piece = pieces[i]
            run.append((piece.pts[::-1] if rev else piece.pts, piece.max_len))
            sewn[piece.section] = True
            left[i] = False
            return run[-1][0][-1]

        def todo(shape: int) -> np.ndarray:
            """Pieces of this shape that are next in line: its lowest unsewn layer."""
            members = left & (comp == shape)
            return members & (layer == layer[members].min()) if members.any() else members

        first = int(np.where(layer == layer.min(), starts[:, 0] + starts[:, 1], np.inf).argmin())  # top-left-most
        pos: Point | None = None
        prev_shape = 0
        for shape in self._shape_tour(comp, pieces, int(comp[first])):
            members = todo(shape)
            if pos is None:
                pos = sew(first, False)
            else:
                # Getting to the next shape.
                i, rev = nearest(members, pos)
                if math.dist(pos, start_of(i, rev)) > direct:
                    walk = self.travel(pos, start_of(i, rev), sewn, extra) if extra is not None else None
                    if walk is not None:  # underneath colors that are sewn later
                        run.append((walk, step))
                    else:
                        # Leave from, and arrive at, the points where the two
                        # shapes are closest, so only the gap is jumped.
                        hop = None
                        if prev_shape > 0 and shape > 0:
                            a, b = self.closest_points(prev_shape, shape)
                            if math.dist(pos, start_of(i, rev)) - math.dist(a, b) >= HOP_SAVING_MM * 10:
                                j, jrev = nearest(members, b)
                                out = self.travel(pos, a, sewn, None)
                                back = self.travel(b, start_of(j, jrev), sewn, None)
                                if out is not None and back is not None:
                                    hop, i, rev = (a, b, out, back), j, jrev
                        if hop is None:
                            jump(pos, start_of(i, rev))
                        else:
                            a, b, out, back = hop
                            run.append((out, step))
                            if math.dist(a, b) > direct:
                                jump(a, b)
                            run.append((back, step))
                pos = sew(i, rev)

            # The rest of this shape: there is always a way through it.
            while (members := todo(shape)).any():
                i, rev = nearest(members, pos)
                if math.dist(pos, start_of(i, rev)) > direct:
                    walk = self.travel(pos, start_of(i, rev), sewn, None)
                    if walk is None and extra is not None:
                        walk = self.travel(pos, start_of(i, rev), sewn, extra)
                    if walk is not None:
                        run.append((walk, step))
                    else:
                        jump(pos, start_of(i, rev))
                pos = sew(i, rev)
            prev_shape = shape
        plan.runs.append(run)
        return plan


# --- Outline strokes ---------------------------------------------------------


def chain_lines(points: list[np.ndarray], px_mm: float) -> list[list[tuple[int, bool, bool]]]:
    """Join strokes that meet at junctions into continuous chains.

    ``points`` are the strokes' center lines (pixel coords). Returns, per
    connected group of strokes, the order to sew them in as
    ``(stroke index, reversed, retrace)``. Every stroke appears exactly once
    with ``retrace=False``; extra ``retrace=True`` passes walk back along a
    stroke to reach the next one, which is what replaces the jump.
    """
    n = len(points)
    if not n:
        return []
    ends = np.array([p[0] for p in points] + [p[-1] for p in points])  # node candidates
    parent = list(range(2 * n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    near = JUNCTION_MM / px_mm
    order = np.argsort(ends[:, 0])
    xs = ends[order, 0]
    for oi, i in enumerate(order):
        j = oi + 1
        while j < len(order) and xs[j] - xs[oi] <= near:
            k = order[j]
            if math.dist(ends[i], ends[k]) <= near:
                parent[find(i)] = find(k)
            j += 1
    node_of = [find(i) for i in range(2 * n)]
    length = [float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in points]

    # Multigraph: adj[node] = [(other node, stroke, reversed)]
    adj: dict[int, list[tuple[int, int, bool]]] = {}
    for s in range(n):
        u, v = node_of[s], node_of[n + s]
        adj.setdefault(u, []).append((v, s, False))
        adj.setdefault(v, []).append((u, s, True))

    # Connected groups of strokes.
    group: dict[int, int] = {}
    n_groups = 0
    for start in adj:
        if start in group:
            continue
        gid, stack = n_groups, [start]
        n_groups += 1
        group[start] = gid
        while stack:
            u = stack.pop()
            for v, _, _ in adj[u]:
                if v not in group:
                    group[v] = gid
                    stack.append(v)

    def shortest(src: int) -> tuple[dict[int, float], dict[int, tuple[int, int, bool]]]:
        dist, prev = {src: 0.0}, {}
        heap = [(0.0, src)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist.get(u, math.inf):
                continue
            for v, s, rev in adj[u]:
                nd = d + length[s]
                if nd < dist.get(v, math.inf):
                    dist[v], prev[v] = nd, (u, s, rev)
                    heapq.heappush(heap, (nd, v))
        return dist, prev

    chains = []
    for gid in range(n_groups):
        nodes = [u for u in adj if group[u] == gid]
        # edges[node] = [(other node, stroke, reversed, retrace, edge id)]
        edges: dict[int, list[tuple[int, int, bool, bool, int]]] = {u: [] for u in nodes}
        eid = 0
        for u in nodes:
            for v, s, rev in adj[u]:
                if not rev:
                    edges[u].append((v, s, False, False, eid))
                    edges[v].append((u, s, True, False, eid))
                    eid += 1

        # A drawing can be sewn in one pass only if at most two junctions have
        # an odd number of strokes. Pair up the rest, nearest first, and walk
        # the strokes between each pair a second time.
        odd = [u for u in nodes if len(edges[u]) % 2]
        if len(odd) > 2:
            paths = {u: shortest(u) for u in odd}
            pairs = sorted((paths[u][0][v], u, v) for i, u in enumerate(odd) for v in odd[i + 1 :] if v in paths[u][0])
            unpaired = set(odd)
            for _, u, v in pairs:
                if len(unpaired) <= 2:
                    break
                if u in unpaired and v in unpaired:
                    unpaired -= {u, v}
                    prev, w = paths[u][1], v
                    while w != u:
                        q, s, rev = prev[w]
                        edges[q].append((w, s, rev, True, eid))
                        edges[w].append((q, s, not rev, True, eid))
                        eid += 1
                        w = q
            odd = sorted(unpaired)

        # Hierholzer: one continuous route over every edge.
        used: set[int] = set()
        start = odd[0] if odd else nodes[0]
        stack: list[tuple[int, tuple[int, bool, bool] | None]] = [(start, None)]
        route: list[tuple[int, bool, bool]] = []
        while stack:
            u, via = stack[-1]
            while edges[u] and edges[u][-1][4] in used:
                edges[u].pop()
            if edges[u]:
                v, s, rev, retrace, e = edges[u].pop()
                used.add(e)
                stack.append((v, (s, rev, retrace)))
            else:
                stack.pop()
                if via is not None:
                    route.append(via)
        route.reverse()
        chains.append(route)
    return chains


# --- Color order -------------------------------------------------------------


def order_units(keys: list, price, areas: dict) -> tuple[list, float]:
    """Best sewing order for a group of units, and what it costs.

    ``price(u, w)`` is the cost (in mm of visible loose thread) of sewing w
    BEFORE u: u's jump threads that cross w stay uncovered, and u's fill may
    bury w's outline strokes. Ties and near-ties keep bigger areas first.
    Exact, by dynamic programming over subsets (there are at most a dozen).
    """
    n = len(keys)
    if n <= 1:
        return list(keys), 0.0
    by_area = sorted(range(n), key=lambda i: (-areas[keys[i]], i))
    rank = {i: r for r, i in enumerate(by_area)}
    cost = [
        [0.0 if i == j else price(keys[i], keys[j]) + (INVERSION_MM if rank[j] > rank[i] else 0.0) for j in range(n)]
        for i in range(n)
    ]
    size = 1 << n
    # after[i][done]: cost of sewing unit i once the units in `done` are sewn.
    after = np.zeros((n, size))
    for done in range(1, size):
        low = (done & -done).bit_length() - 1
        after[:, done] = after[:, done & (done - 1)] + [cost[i][low] for i in range(n)]
    best = np.full(size, np.inf)
    last = np.full(size, -1)
    best[0] = 0.0
    for done in range(size):  # every subset comes after all its own subsets
        for i in range(n):
            if not done >> i & 1:
                nxt = done | 1 << i
                total = best[done] + after[i, done]
                if total < best[nxt] - 1e-9:
                    best[nxt], last[nxt] = total, i
    out, done = [], size - 1
    while done:
        i = int(last[done])
        out.append(keys[i])
        done &= ~(1 << i)
    return out[::-1], float(best[size - 1])
