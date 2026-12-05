"""Road junctions of a track (from its traffic paths) and which ones Crash events already use.

A junction is where two traffic paths of different directions cross at the same
height (within ``SAME_LEVEL`` units), seen from above. Crossings closer than
``MERGE`` units are one junction. A junction is *used* when an event's pickups
(which sit around its crash area) or its start are within ``USED_RADIUS`` of it.
"""
from __future__ import annotations

from collections import defaultdict
import math

from resources.start_grid import read_grid

SAME_LEVEL = 4.0
MERGE = 40.0
USED_RADIUS = 150.0
CELL = 50.0
MIN_ANGLE = math.radians(25)   # paths meeting at a smaller angle run side by side, not across


def _segments(paths):
    for path in paths:
        points = path.get("control_centers") or path.get("center") or []
        for a, b in zip(points, points[1:]):
            if math.hypot(b[0] - a[0], b[2] - a[2]) > 1e-6:
                yield path["id"], a, b


def _cross(a, b, c, d):
    """Intersection of segments ab and cd seen from above (x, z), with both heights, or None."""
    r = (b[0] - a[0], b[2] - a[2])
    s = (d[0] - c[0], d[2] - c[2])
    denominator = r[0] * s[1] - r[1] * s[0]
    if abs(denominator) < 1e-9:
        return None
    qp = (c[0] - a[0], c[2] - a[2])
    t = (qp[0] * s[1] - qp[1] * s[0]) / denominator
    u = (qp[0] * r[1] - qp[1] * r[0]) / denominator
    if not (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0):
        return None
    sine = abs(denominator) / (math.hypot(*r) * math.hypot(*s))
    if sine < math.sin(MIN_ANGLE):
        return None
    x, z = a[0] + t * r[0], a[2] + t * r[1]
    return (x, a[1] + t * (b[1] - a[1]), z), c[1] + u * (d[1] - c[1])


def find_junctions(roads: dict) -> list[dict]:
    """Junctions of a track: dict(centre, paths, crossings), largest first."""
    cells = defaultdict(list)
    for segment in _segments(roads.get("paths", [])):
        _, a, b = segment
        x0, x1 = sorted((a[0], b[0]))
        z0, z1 = sorted((a[2], b[2]))
        for i in range(int(math.floor(x0 / CELL)), int(math.floor(x1 / CELL)) + 1):
            for j in range(int(math.floor(z0 / CELL)), int(math.floor(z1 / CELL)) + 1):
                cells[(i, j)].append(segment)
    crossings = {}
    for items in cells.values():
        for k, (p1, a, b) in enumerate(items):
            for p2, c, d in items[k + 1:]:
                if p1 == p2:
                    continue
                hit = _cross(a, b, c, d)
                if hit is None:
                    continue
                point, other_height = hit
                if abs(point[1] - other_height) > SAME_LEVEL:
                    continue  # a bridge over another road
                key = (round(point[0], 1), round(point[2], 1), min(p1, p2), max(p1, p2))
                crossings[key] = (point, {p1, p2})
    clusters = []
    for point, pair in crossings.values():
        for cluster in clusters:
            if math.dist(cluster["centre"], point) < MERGE:
                cluster["points"].append(point)
                cluster["paths"] |= pair
                n = len(cluster["points"])
                cluster["centre"] = tuple(sum(p[i] for p in cluster["points"]) / n for i in range(3))
                break
        else:
            clusters.append({"centre": point, "points": [point], "paths": set(pair)})
    result = [{"centre": c["centre"], "paths": sorted(c["paths"]), "crossings": len(c["points"])}
              for c in clusters]
    return sorted(result, key=lambda j: (-len(j["paths"]), -j["crossings"]))


def event_spots(data: bytes, events) -> list[tuple]:
    """(event key, start position, pickup centre) of the events of one track file."""
    spots = []
    for event in events:
        try:
            grid = read_grid(data, event.bgd_stage_offset)
        except ValueError:
            continue
        points = [p.position for p in grid.pickups] or [grid.position]
        centre = tuple(sum(p[i] for p in points) / len(points) for i in range(3))
        spots.append((event.key, grid.position, centre))
    return spots


def mark_used(junctions, spots, radius=USED_RADIUS):
    """Add 'used_by' (event keys) and 'nearest' (distance to the closest event spot) to each junction."""
    for junction in junctions:
        used, nearest = [], math.inf
        for key, start, centre in spots:
            d = min(math.dist(junction["centre"], start), math.dist(junction["centre"], centre))
            nearest = min(nearest, d)
            if d < radius:
                used.append(key)
        junction["used_by"] = used
        junction["nearest"] = nearest
    return junctions
