"""The game's walls: where a car may drive on a track, from the corridor table of GAMEDATA.BGD.

Burnout 3 closes the roads a track does not use with glowing barriers that show only
when the car is near (players call them invisible walls). A level moved by the editor
can start behind one, drive through one or face one right after the start, which is
what a play test of level 76 moved along its own track showed (ledger
.investigations/event-places).

Evidence (USA disc, all 36 track files):

* The u32 at 0x274 of a track file is the offset of its corridor data, and every stage
  of the file gives that same block as its resource 3, running to the end of the file.
  The event loader (FUN_0014f050) hands it to FUN_00271920, which adds the block's
  address to the words at +0x14, +0x18, +0x1C and +0x20 and turns the three offsets of
  each entry into pointers; the loader keeps the entry table at 0x64D348, the number of
  entries (+0x04) at 0x64D358 and a pointer to each entry at 0x522690 + 8 * i.
* +0x20 is the offset of the vertices (always 0xB0): 16-byte (x, y, z, 0) records up to
  the entry table (+0x14).
* Each 16-byte entry (a, b, c, flags) is a corridor of n = (flags & 0xFFFF) + 1 cross
  sections, a closed loop when flags & 0x10000. a, b and c are offsets from the entry
  itself: at a, n pairs of u16 vertex indices (left edge, right edge); at b, a pair of
  floats per section (distance along, width); at c, a 10-byte record per section: a
  route node, a kind word, the corridors beside it (left, right; 0xFF none) and the
  matching section in each of them.
* The low three bits of the kind word's high byte are the section's kind. The game
  treats kind 5 as closed: its nearest-section search (FUN_00148a80) skips corridors of
  kind 5, a look-ahead (FUN_00148c20) stops at a kind-5 section, and the drivers'
  obstacle scan (FUN_0013df60) marks kind-5 sections beside and ahead of a car as
  walls. Kind-5 corridors are the wide bands beyond the verges of the race route, the
  mouths of the side roads and the islands where a road forks off.
* All 100 original Crash starts lie in corridors of other kinds, and 51 of the 53
  original drives that could be traced stay in them up to 15 units before the junction
  (the other two leave on a road that is not the car's). In a play test of level 76
  moved along its own track the car, driven straight ahead, hit the glowing barrier
  exactly on the edge between a kind-4 corridor and a kind-5 one, and a run that
  steered along the road stayed inside and reached the traffic. With the start this
  module makes the editor pick there instead (60 units of straight road ahead, 40
  before), the car driven straight reached the traffic and totaled 2 vehicles, where the
  old start hit the barrier about 30 units ahead and totaled none.

ASSUMPTION A-0003 (NOT VALIDATED): the glowing barriers stand on the edges of the
area covered by corridors whose kind is not 5 (the "open" area); a car outside it
meets a wall.

The race route (Walls.route_way): when a car has no stretch yet, the game's tracking
(FUN_0014ca20) calls FUN_00148a80 with the car's position, and the car takes the
stretch found there and the way its corridor runs. The search runs on the vector unit
(0x148B7C-0x148BA4), in single precision: the centre of a stretch is
(((v0 + v1) + v2) + v3) * 0.25 with the corners in the order of its record (left and
right of the section, then of the next one), the distance is ((dx^2 + dy^2) + dz^2),
and a stretch wins only when its distance is strictly smaller, so the first one found
keeps a tie. Every step rounds toward zero, as the PS2 does and as PCSX2 does with its
default VU rounding mode (Chop/Zero; the user's setting, and the game database sets no
other for this game). Where two corridors share their corners in opposite order (the two
passes of the race along one street of Tropical Drive) the two distances are equal or one
rounding step apart, so the rounding decides which pass, and with it which way, the game
takes. In every original level the stretch found runs the car's way; in the play tests,
moved starts where it ran the other way had the red barrier in front of the car (levels
2, 4 and 26 of a test, level 4 of the mega test). Of the three starts played on that
street of Tropical Drive (levels 4 and 6 of the mega test, and the level moved there in
the merged ISO), only this arithmetic gives the pass the play tests showed for all three:
rounding to nearest would put the barrier in front of the car in level 6, double precision
in the moved level (ledger .investigations/event-places). The editor asks for the same
answer at the start and at points around it (ROUTE_JITTER), so a start that rests on a
rounding step is not used.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct

REGION = 0x274          # u32 of the track file header: offset of the corridor data
ENTRY_COUNT, ENTRY_TABLE, VERTICES = 0x04, 0x14, 0x20
ENTRY_SIZE, VERTEX_SIZE, RECORD_SIZE = 0x10, 0x10, 10
LOOP = 0x10000
CLOSED_KIND = 5         # ASSUMPTION A-0003: the kind of section the walls close off
# Points around a start where the game must find the same way: the car may settle a little before its first
# tracking (x, y, z offsets in units).
ROUTE_JITTER = ((0.0, 0.0, 0.0), (0.0, -0.5, 0.0), (0.0, 0.5, 0.0), (0.25, 0.0, 0.0), (-0.25, 0.0, 0.0),
                (0.0, 0.0, 0.25), (0.0, 0.0, -0.25))
CAR_HALF_WIDTH = 1.25   # a car is about 2.5 units wide
STRAIGHT_AHEAD = 45.0   # room the car needs ahead of its start before a wall (97 of the 100 originals have it)
SPOT_MARGIN = 20.0      # the drive is checked up to this far before the junction: original
                        # junctions lie on the edge of the open area, where the side roads close
CELL = 25.0


@dataclass(frozen=True)
class Corridor:
    index: int
    loop: bool
    sections: tuple     # ((left x, z), (right x, z)) per cross section
    kinds: tuple        # the kind of each stretch between two cross sections
    heights: tuple = ()  # (left y, right y) per cross section


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def read_corridors(bgd: bytes) -> list[Corridor]:
    """The corridors of a track file (raises ValueError when the block is not in the researched layout)."""
    try:
        region = _u32(bgd, REGION)
        count, table, vertices = (_u32(bgd, region + ENTRY_COUNT), _u32(bgd, region + ENTRY_TABLE),
                                  _u32(bgd, region + VERTICES))
    except struct.error:
        raise ValueError("The track file has no corridor table.") from None
    if (not 0x800 <= region < len(bgd) or not 1 <= count <= 255 or vertices % VERTEX_SIZE
            or not vertices < table <= len(bgd) - region - count * ENTRY_SIZE):
        raise ValueError("The track's corridor table is not in the researched layout.")
    nverts = (table - vertices) // VERTEX_SIZE
    points = [struct.unpack_from("<3f", bgd, region + vertices + VERTEX_SIZE * i) for i in range(nverts)]
    corridors = []
    for k in range(count):
        entry = region + table + ENTRY_SIZE * k
        a, b, c, flags = struct.unpack_from("<4I", bgd, entry)
        n = (flags & 0xFFFF) + 1
        loop = bool(flags & LOOP)
        if n < 2 or entry + a + 4 * n > len(bgd) or entry + c + RECORD_SIZE * (n - 1) > len(bgd):
            raise ValueError(f"Corridor {k} of the track runs past the end of the file.")
        pairs = [struct.unpack_from("<2H", bgd, entry + a + 4 * i) for i in range(n)]
        if any(left >= nverts or right >= nverts for left, right in pairs):
            raise ValueError(f"Corridor {k} of the track names a vertex the table does not have.")
        # One record per stretch (a corridor that is not a loop ends with a record that closes it).
        kinds = tuple(bgd[entry + c + RECORD_SIZE * i + 3] & 7 for i in range(n - 1))
        sections = tuple(((points[left][0], points[left][2]), (points[right][0], points[right][2]))
                         for left, right in pairs)
        heights = tuple((points[left][1], points[right][1]) for left, right in pairs)
        corridors.append(Corridor(k, loop, sections, kinds, heights))
    return corridors


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _in_triangle(p, a, b, c):
    d1, d2, d3 = _cross(a, b, p), _cross(b, c, p), _cross(c, a, p)
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def single(value: float) -> float:
    """``value`` rounded to the nearest single-precision float."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def chopped(value: float) -> float:
    """``value`` as a single-precision float rounded toward zero, as the PS2 rounds."""
    near = single(value)
    if abs(near) > abs(value):
        near = struct.unpack("<f", struct.pack("<I", struct.unpack("<I", struct.pack("<f", near))[0] - 1))[0]
    return near


def _game_centre(corners):
    """The centre of a stretch's four corners ((x, y, z) each, in the order of its record) as FUN_00148a80
    computes it."""
    return tuple(chopped(chopped(chopped(chopped(corners[0][k] + corners[1][k]) + corners[2][k])
                                 + corners[3][k]) * 0.25) for k in range(3))


def _game_gap(centre, point):
    """The squared distance from ``point`` to ``centre`` as FUN_00148a80 computes it."""
    d = [chopped(centre[k] - point[k]) for k in range(3)]
    return chopped(chopped(chopped(d[0] * d[0]) + chopped(d[1] * d[1])) + chopped(d[2] * d[2]))


class Walls:
    """The open area of a track (corridors whose kind is not CLOSED_KIND) and tests against it."""

    def __init__(self, corridors):
        self.corridors = list(corridors)
        self._cells = {}
        # (centre (x, y, z), the game's single-precision centre, way (dx, dz)) of each stretch the game's
        # route search takes, in the order it looks at them.
        self._route = []
        for corridor in self.corridors:
            s, h = corridor.sections, corridor.heights
            if len(s) < 2 or corridor.kinds[0] == CLOSED_KIND:
                continue
            for i in range(len(s) - 1):
                (l0, r0), (l1, r1) = s[i], s[i + 1]
                (y0, y1), (y2, y3) = (h[i], h[i + 1]) if h else ((0.0, 0.0), (0.0, 0.0))
                corners = ((l0[0], y0, l0[1]), (r0[0], y1, r0[1]), (l1[0], y2, l1[1]), (r1[0], y3, r1[1]))
                centre = tuple(sum(c[k] for c in corners) / 4 for k in range(3))
                dx, dz = (l1[0] + r1[0] - l0[0] - r0[0]) / 2, (l1[1] + r1[1] - l0[1] - r0[1]) / 2
                length = math.hypot(dx, dz) or 1.0
                self._route.append((centre, _game_centre(corners), (dx / length, dz / length)))
        for corridor in self.corridors:
            s = corridor.sections
            for i in range(len(s) - 1):
                if corridor.kinds[i] == CLOSED_KIND:   # ASSUMPTION A-0003
                    continue
                quad = (s[i][0], s[i][1], s[i + 1][1], s[i + 1][0])
                xs, zs = [p[0] for p in quad], [p[1] for p in quad]
                for gx in range(math.floor(min(xs) / CELL), math.floor(max(xs) / CELL) + 1):
                    for gz in range(math.floor(min(zs) / CELL), math.floor(max(zs) / CELL) + 1):
                        self._cells.setdefault((gx, gz), []).append(quad)

    def open_at(self, point) -> bool:
        """Whether a car can be at ``point`` ((x, y, z) or (x, z)): inside a corridor that is not closed."""
        x, z = (point[0], point[2]) if len(point) == 3 else point
        for q in self._cells.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            if _in_triangle((x, z), q[0], q[1], q[2]) or _in_triangle((x, z), q[0], q[2], q[3]):
                return True
        return False

    def open_across(self, point, direction, half_width=CAR_HALF_WIDTH) -> bool:
        """Whether a car at ``point`` heading along ``direction`` ((dx, dz)) fits in the open area."""
        x, z = (point[0], point[2]) if len(point) == 3 else point
        length = math.hypot(direction[0], direction[1]) or 1.0
        rx, rz = -direction[1] / length, direction[0] / length
        return all(self.open_at((x + rx * o, z + rz * o)) for o in (-half_width, 0.0, half_width))

    def _near(self, point, reach=0.0):
        """The route stretches that could be the game's nearest to ``point`` or to a point within ``reach``
        of it, in the game's order (a margin wide enough for any single-precision rounding)."""
        x, y, z = point
        gaps = [(c[0] - x) ** 2 + (c[1] - y) ** 2 + (c[2] - z) ** 2 for c, _game, _way in self._route]
        if not gaps:
            return []
        limit = (math.sqrt(min(gaps)) + 2 * reach + 0.5) ** 2 * 1.02 + 1.0
        return [entry for entry, gap in zip(self._route, gaps) if gap <= limit]

    @staticmethod
    def _pick(candidates, point):
        """The way of the stretch FUN_00148a80 finds for ``point`` among ``candidates``: the smallest
        single-precision distance, the first one found on a tie."""
        p = tuple(single(v) for v in point)
        best = None
        for _centre, game, way in candidates:
            gap = _game_gap(game, p)
            if best is None or gap < best[0]:
                best = (gap, way)
        return None if best is None else best[1]

    def route_way(self, point):
        """The way ((dx, dz), a unit vector) the race route runs where the game takes a car at ``point``
        ((x, y, z)) to be: the stretch its nearest-section search (FUN_00148a80) finds, computed as the
        module notes say. None when the track has no such stretch."""
        point = tuple(point) if len(point) == 3 else (point[0], 0.0, point[1])
        return self._pick(self._near(point), point)

    def route_ways(self, point) -> list:
        """route_way at ``point`` and at the points ROUTE_JITTER around it."""
        point = tuple(point) if len(point) == 3 else (point[0], 0.0, point[1])
        candidates = self._near(point, max(math.hypot(*o) for o in ROUTE_JITTER))
        return [self._pick(candidates, tuple(point[k] + offset[k] for k in range(3))) for offset in ROUTE_JITTER]

    def straight_run(self, point, direction, limit=300.0, step=0.5, half_width=CAR_HALF_WIDTH) -> float:
        """How far a car can drive straight from ``point`` along ``direction`` before it meets a wall."""
        x, z = (point[0], point[2]) if len(point) == 3 else point
        length = math.hypot(direction[0], direction[1]) or 1.0
        dx, dz = direction[0] / length, direction[1] / length
        run = 0.0
        while run < limit:
            if not self.open_across((x + dx * run, z + dz * run), (dx, dz), half_width):
                return run
            run += step
        return limit


def read_walls(bgd: bytes) -> Walls:
    return Walls(read_corridors(bgd))
