"""The two camera paths of a Crash level: the intro (DATA/INTRO.KFS) and the score screen (DATA/AFTER.KFS).

Both files start with a count (u32) and one 16-byte entry per path: u64 key, u32 size, u32
offset. A path's data is at 0x800 + its offset: four words (1, frames, frames * 0x20, x),
then ``frames`` keyframes of 0x20 bytes. x is 0, or 20.0 in three AFTER.KFS paths.
INTRO.KFS finds a level's path by its event key and AFTER.KFS by its level number (1-100,
as a 12-digit identifier); each AFTER.KFS path passes within 63 units of its level's
pickups. Each file has the 100 paths of the 100 levels. The last path of a file declares a
whole sector, but the file ends right after its data.

A keyframe, as the game reads it (SLUS_210.50: FUN_004471a0, FUN_00447000, FUN_00446a90,
FUN_00374920):
  +0     time, never decreasing (INTRO.KFS: from 0 to 9-18, like seconds); the camera
         reaches the next keyframe at its time
  +4     camera point (three floats)
  +0x10  camera rotation, a packed quaternion (unpack_rotation)
  +0x14  flags: bit 31 marks a keyframe; bits 0-3 what the keyframe is placed in (0 the
         world, 1 and 2 an object); bits 4-7 how the camera goes on (0 holds, then cuts to
         the next keyframe; 1 and 2 move to it over the time between them); bits 8-9 and
         10-11 signal the game (INTRO.KFS sets 2 in bits 10-11 of each last keyframe)
  +0x18  the object (byte), +0x19 the field of view (byte; degrees = byte * 120 / 255),
         then zeros.
Every keyframe in the game's two files is placed in the world.

The intro camera plays its keyframes. The score camera uses only the points of its path
(FUN_00446300): it runs along them as a curve and looks at the point 40 units further on, 4
units lower. The stretch it runs goes from 40 units before to 16 after the part of the
curve nearest a list of cars (FUN_00353780; read as the cars of the crash).

move_camera moves each point and turns each rotation like the level; the rest stays. In
PCSX2 both cameras of moved levels followed them, on another track
(resources/track_transfer.py) and at another junction of the same track. A path that keeps the
shape it had at the old place passes through buildings or trees at the new one, flies in the
void or under the ground (a play test showed it, Marina Mayhem moved to another track): the
game's paths sit over the roads of their own place (96-97 % of the points), such a path mostly
does not (38-43 %). So move_camera fits the path to the car's road at the new place (_fit): each
point keeps its distance along that road, its offset beside it, within the street, and its height
over it. The levels whose car leaves its road before the crash have no such road and keep the shape
of their paths.
"Move the whole level" lays both paths along the car's road instead unless the user chooses
otherwise (follow_rail), at the heights of the game's own paths over the road.

Either camera can also take a path drawn in the editor (draw_path): a few points, each with
what the camera looks at there. The game flies it as drawn (play test of Shut Up and Jump moved
to another track). That path began 91 units from the nearest road and 43 over it and showed the
edge of the map there; the same flight over the road showed the whole street, also from the crash
back to the car. FAR_FROM_ROAD and TOO_HIGH are the limits the game's own intros keep.
"""
from __future__ import annotations

import bisect
import collections
from dataclasses import dataclass
import math
from pathlib import Path
import struct

from editor.catalog import encode_identifier

INTRO = "DATA/INTRO.KFS"      # relative to the game root, as in an export
AFTER = "DATA/AFTER.KFS"
CAMERA_DATA = 0x800           # an entry's data is at 0x800 + its offset
FRAME = 0x20
ROTATION = 0x10               # a keyframe's packed rotation
INTRO_HEIGHT = (5.0, 8.0)     # a road intro flies this high over the road at its first and its last keyframe
SCORE_HEIGHT = 7.0            # a road score camera runs this high (the game's own paths: about 5 to 7)
BEHIND_CAR = 20.0             # a road intro starts this far behind the car
BEFORE_JUNCTION = 25.0        # and ends this far before the junction, looking at it
SCORE_SPAN = (160.0, 100.0)   # a road score camera runs from this far before the junction to this far past it
LOOK_AHEAD = 40.0             # the score camera looks this far ahead along its path, 4 units lower
HEADROOM = 2.5                # under a bridge a road camera stays this far below the bridge's road surface
LOWEST = 1.5                  # but at least this high over its own road
OWN_LOWEST = 0.5              # a level's own path fitted to a new road stays this high over it (the game's own: 0.4 and up)
OWN_BEND = 10.0               # it turns with the road as the road runs from this far before to this far after a point
STREET_EDGE = 3.5             # and goes at most this far past its outermost lanes, or as far as at the old place
MAX_SPEED = 45.0              # a road intro flies at most this fast (units a second): from a far start it begins nearer
SMOOTH = 0x80000020           # flags of a keyframe the camera leaves by moving on to the next one
RAIL_STEP_MARGIN = 5.0        # a bridge this close to the stretch around a keyframe lowers it too
LOOKS = ("ahead", "crash", "car")   # what a drawn intro looks at: ahead along its path, the crash area, the player's car
SHORTEST_DRAWN = 10.0         # a drawn path is at least this long
FASTEST_ORIGINAL = 61.0       # units a second: the fastest of the game's own intros, on average
FAR_FROM_ROAD = 40.0          # 95 of the game's 100 intros stay this close to the centre line of a road
TOO_HIGH = 22.0               # and all of them at most this high over it


@dataclass(frozen=True)
class CameraPoint:
    """A point of a drawn camera path: where the camera passes and what it looks at there (LOOKS)."""
    position: tuple[float, float, float]
    look: str = "ahead"


@dataclass(frozen=True)
class DrawnCameras:
    """The drawn paths of a level's cameras (an empty one leaves that camera as it is), with the
    centre of the crash area and the player's car, which an intro point can look at."""
    intro: tuple[CameraPoint, ...] = ()
    score: tuple[CameraPoint, ...] = ()
    crash: tuple[float, float, float] = (0.0, 0.0, 0.0)
    car: tuple[float, float, float] = (0.0, 0.0, 0.0)


def unpack_rotation(word: int) -> tuple[float, float, float, float]:
    """The camera rotation (quaternion x, y, z, w) packed in a keyframe word, unpacked as the
    game does it (FUN_00446a90 in SLUS_210.50). Bits 14-31 are a point n of an octant of
    the sphere: ring k = floor(sqrt(n)), theta = 90 deg * k / 511, phi = 90 deg * (n - k * k)
    / (2k). Bits 0-9 are |w| * 1023; with r = sqrt(1 - w * w), x = r sin(phi), y = r cos(theta)
    and z is what the unit length leaves. Bits 10-13 negate x, y, z and w."""
    n = word >> 14
    k = math.isqrt(n)
    s = (word & 0x3FF) / 1023
    r = math.sqrt(1 - s * s)
    if r <= 0.001:
        return 0.0, 0.0, 0.0, s                       # the game skips the signs here
    phi = 0.0 if k == 0 else math.pi / 2 * (n - k * k) / (2 * k)
    x, y = r * math.sin(phi), r * math.cos(math.pi / 2 * k / 511)
    rest = 1 - x * x - y * y - s * s
    q = [x, y, math.sqrt(rest) if rest > 0 else 0.0, s]
    for bit, axis in ((0x400, 0), (0x800, 1), (0x1000, 2), (0x2000, 3)):
        if word & bit:
            q[axis] = -q[axis]
    return q[0], q[1], q[2], q[3]


def camera_axes(q) -> tuple[float, ...]:
    """The right, up and at rows (9 numbers) the game builds from the quaternion ``q``; the
    camera looks along at. The game does not normalise ``q``."""
    x, y, z, w = q
    return (1 - 2 * y * y - 2 * z * z, 2 * x * y + 2 * z * w, 2 * x * z - 2 * y * w,
            2 * x * y - 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z + 2 * x * w,
            2 * x * z + 2 * y * w, 2 * y * z - 2 * x * w, 1 - 2 * x * x - 2 * y * y)


def pack_rotation(q) -> int:
    """The keyframe word whose camera axes, as the game builds them, are nearest those of the
    quaternion ``q`` (x, y, z, w). The packing is coarse where z is small next to y: the
    game's own words are up to a few degrees off there too."""
    length = math.sqrt(sum(c * c for c in q))
    if not length:
        raise ValueError("A camera rotation cannot be zero.")
    x, y, z, w = (c / length for c in q)
    want = camera_axes((x, y, z, w))
    signs = (0x400 if x < 0 else 0) | (0x800 if y < 0 else 0) | (0x1000 if z < 0 else 0) | (0x2000 if w < 0 else 0)
    v = math.sqrt(x * x + y * y + z * z)
    theta = math.acos(min(1.0, abs(y) / v)) if v else 0.0
    k0, s0 = round(theta / (math.pi / 2) * 511), round(abs(w) * 1023)
    best = None
    for s in range(max(0, s0 - 1), min(1023, s0 + 1) + 1):
        r = math.sqrt(1 - (s / 1023) ** 2)
        for k in range(max(0, k0 - 2), min(511, k0 + 2) + 1):
            # j from x, and j from the x that leaves the right z beside this ring's y
            y_k = r * math.cos(math.pi / 2 * k / 511)
            guesses = set()
            for x_want in (abs(x), math.sqrt(max(0.0, r * r - y_k * y_k - z * z))):
                phi = math.asin(min(1.0, x_want / r)) if r > 0.001 else 0.0
                j0 = round(phi / (math.pi / 2) * 2 * k)
                guesses.update(range(max(0, j0 - 2), min(2 * k, j0 + 2) + 1))
            for j in guesses:
                word = (k * k + j) << 14 | signs | s
                miss = sum((a - b) ** 2 for a, b in zip(camera_axes(unpack_rotation(word)), want))
                if best is None or miss < best[0]:
                    best = (miss, word)
    return best[1]


def turn_rotation(word: int, angle: float) -> int:
    """``word`` turned about the vertical axis as relocate.Mover turns points by ``angle``."""
    if math.isclose(math.remainder(angle, math.tau), 0.0, abs_tol=1e-12):
        return word
    x, y, z, w = unpack_rotation(word)
    # Mover.point turns (x, z) by angle, a turn by -angle about +y: quaternion (0, ty, 0, tw), applied first.
    ty, tw = -math.sin(angle / 2), math.cos(angle / 2)
    return pack_rotation((tw * x + ty * z, tw * y + ty * w, tw * z - ty * x, tw * w - ty * y))


def _quaternion(m) -> tuple[float, float, float, float]:
    """The quaternion (x, y, z, w) of the rotation matrix ``m`` (rows; its columns are the camera axes)."""
    (m00, m01, m02), (m10, m11, m12), (m20, m21, m22) = m
    trace = m00 + m11 + m22
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        return (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, s / 4
    if m00 >= m11 and m00 >= m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2
        return s / 4, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s
    if m11 >= m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2
        return (m01 + m10) / s, s / 4, (m12 + m21) / s, (m02 - m20) / s
    s = math.sqrt(1.0 + m22 - m00 - m11) * 2
    return (m02 + m20) / s, (m12 + m21) / s, s / 4, (m10 - m01) / s


def look_rotation(direction) -> int:
    """The keyframe word of a camera looking along ``direction`` without roll: its up axis in the
    vertical plane of the look and pointing up, as in all of the game's own intro keyframes."""
    length = math.sqrt(sum(c * c for c in direction))
    if not length:
        raise ValueError("A camera must look somewhere.")
    ax, ay, az = (c / length for c in direction)
    side = math.hypot(ax, az)
    rx, rz = (az / side, -ax / side) if side > 1e-6 else (1.0, 0.0)     # right = up x at
    ux, uy, uz = ay * rz, az * rx - ax * rz, -ay * rx                    # up = at x right
    return pack_rotation(_quaternion(((rx, ux, ax), (0.0, uy, ay), (rz, uz, az))))


def look_direction(word: int) -> tuple[float, float, float]:
    """The direction a keyframe's camera looks: the 'at' row of the matrix the game builds."""
    return camera_axes(unpack_rotation(word))[6:]


def after_key(level: int) -> int:
    """The AFTER.KFS key of a level (1-100): its number as a 12-digit identifier."""
    if not 1 <= level <= 100:
        raise ValueError("Level numbers run from 1 to 100.")
    return encode_identifier(f"{level:012d}")


def _frames(kfs: bytes, key: int) -> tuple[int, int]:
    """(start of the data, number of keyframes) of the path of ``key``."""
    count = struct.unpack_from("<I", kfs, 0)[0] if len(kfs) >= 4 else 0
    if 8 + 16 * count > min(len(kfs), CAMERA_DATA):
        raise ValueError("The camera file is not in the researched layout.")
    for index in range(count):
        entry_key, size, offset = struct.unpack_from("<QII", kfs, 8 + 16 * index)
        if entry_key != key:
            continue
        chunk = CAMERA_DATA + offset
        one, frames, length = struct.unpack_from("<3I", kfs, chunk) if chunk + 0x10 <= len(kfs) else (0,) * 3
        if (one != 1 or not frames or length != FRAME * frames or 0x10 + length > size
                or chunk + 0x10 + length > len(kfs)):
            raise ValueError("The camera path of this level is not in the researched layout.")
        return chunk + 0x10, frames
    raise ValueError("The camera file has no path for this level.")


def points(kfs: bytes, key: int) -> list[tuple[float, float, float]]:
    """The camera points of the path of ``key``, in order."""
    start, frames = _frames(kfs, key)
    return [struct.unpack_from("<3f", kfs, start + FRAME * frame + 4) for frame in range(frames)]


def duration(kfs: bytes, key: int) -> float:
    """The seconds between the first and the last keyframe of the path of ``key``."""
    start, frames = _frames(kfs, key)
    first, last = (struct.unpack_from("<f", kfs, start + FRAME * frame)[0] for frame in (0, frames - 1))
    return last - first


def move_camera(kfs: bytes, key: int, mover) -> bytes:
    """A camera file (INTRO.KFS by event key, AFTER.KFS by ``after_key``) with the keyframes
    of ``key`` moved like the level (``mover`` from resources/relocate.py): each point moves
    and each rotation turns by the mover's angle, or both follow the car's road at the new
    place (_fit) when the mover has it; times, flags and field of view stay."""
    start, frames = _frames(kfs, key)
    data = bytearray(kfs)
    spots = [start + FRAME * frame for frame in range(frames)]
    path = [(struct.unpack_from("<3f", kfs, at + 4), struct.unpack_from("<I", kfs, at + ROTATION)[0]) for at in spots]
    if getattr(mover, "rails", None):
        path = _fit(path, *(_Road(*rail) for rail in mover.rails))
    else:
        path = [(mover.point(point), turn_rotation(word, mover.angle)) for point, word in path]
    for at, (point, word) in zip(spots, path):
        struct.pack_into("<3f", data, at + 4, *point)
        struct.pack_into("<I", data, at + ROTATION, word)
    return bytes(data)


class _Road:
    """The car's road at a level's place (relocate.Mover.rails), to place cameras by it."""

    def __init__(self, points, start, _junction, clearances, sides):
        self.points, self.start, self.clearances, self.sides = points, start, clearances, sides
        self.along = _rail_along(points)

    def nearest(self, point) -> float:
        """The distance along the road of its point nearest ``point``."""
        best = None
        for k, (a, b) in enumerate(zip(self.points, self.points[1:])):
            dx, dz = b[0] - a[0], b[2] - a[2]
            length2 = dx * dx + dz * dz
            t = 0.0 if length2 <= 1e-12 else ((point[0] - a[0]) * dx + (point[2] - a[2]) * dz) / length2
            t = min(1.0, max(0.0, t))
            gap = math.hypot(a[0] + t * dx - point[0], a[2] + t * dz - point[2])
            if best is None or gap < best[0]:
                best = (gap, self.along[k] + t * (self.along[k + 1] - self.along[k]))
        return best[1]

    def frame(self, distance):
        """(the road's point at ``distance``, its horizontal direction from OWN_BEND units before to as much after)."""
        low = min(max(distance - OWN_BEND, 0.0), max(self.along[-1] - 2.0 * OWN_BEND, 0.0))
        a, b = (_rail_point(self.points, self.along, low + more) for more in (0.0, 2.0 * OWN_BEND))
        length = math.hypot(b[0] - a[0], b[2] - a[2]) or 1.0
        return _rail_point(self.points, self.along, distance), ((b[0] - a[0]) / length, (b[2] - a[2]) / length)

    def side(self, distance):
        """The offsets of the outermost lanes of its street there (relocate.street_sides)."""
        return self.sides[min(bisect.bisect_left(self.along, distance), len(self.sides) - 1)]


def _fit(path, old: _Road, new: _Road):
    """The keyframes ((point, rotation), ...) of a level's own path with their place by the car's road kept: as
    far along the road from the car's start, as far beside it and as high over it at the new place as at the
    old one, and turned as the road is. Where the new street has no lanes on the side the path flies over, the
    whole path goes to the car's other side, seen as in a mirror, when it fits better there; what still lies
    past the street's edge is drawn in to it. Never under the new road, nor inside a bridge over it."""
    placed = []
    for point, word in path:
        distance = old.nearest(point)
        (x, y, z), way = old.frame(distance)
        x, z, (low, high) = point[0] - x, point[2] - z, old.side(distance)
        beside, there = z * way[0] - x * way[1], distance + new.start - old.start
        edges = (max(STREET_EDGE, low - beside), max(STREET_EDGE, beside - high))    # how far past the outermost lanes
        low, high = new.side(there)
        placed.append((word, way, there, x * way[0] + z * way[1], beside, point[1] - y,
                       (low - edges[0], high + edges[1]), (low - edges[1], high + edges[0])))
    outside = lambda offset, room: max(0.0, room[0] - offset, offset - room[1])     # noqa: E731
    mirrored = (sum(outside(-p[4], p[7]) for p in placed) + 1.0 < sum(outside(p[4], p[6]) for p in placed))
    result = []
    for word, way, there, ahead, beside, height, room, other in placed:
        (x, y, z), (nx, nz) = new.frame(there)
        ahead += there - min(max(there, 0.0), new.along[-1])        # past an end of the new road: straight on
        beside, room = (-beside, other) if mirrored else (beside, room)
        beside = min(max(beside, room[0]), room[1])
        bridge = min((c for c, d in zip(new.clearances, new.along) if c is not None and abs(d - there) <= 2.0 * OWN_BEND),
                     default=None)
        if bridge is not None:
            height = min(height, max(LOWEST, bridge - HEADROOM))
        if mirrored:
            look = look_direction(word)
            along, aside = look[0] * way[0] + look[2] * way[1], look[0] * way[1] - look[2] * way[0]
            word = look_rotation((along * nx - aside * nz, look[1], along * nz + aside * nx))
        else:
            word = turn_rotation(word, math.atan2(nz, nx) - math.atan2(way[1], way[0]))
        result.append(((x + ahead * nx - beside * nz, y + max(height, OWN_LOWEST), z + ahead * nz + beside * nx), word))
    return result


def _rail_along(points) -> list[float]:
    along = [0.0]
    for a, b in zip(points, points[1:]):
        along.append(along[-1] + math.hypot(b[0] - a[0], b[2] - a[2]))
    return along


def _rail_point(points, along, distance, lift=0.0, extend=False):
    """The point ``distance`` along a rail, raised by ``lift``: clamped to the rail's ends, or with
    ``extend`` past its end straight on along its last stretch (at the height of its end)."""
    beyond = distance - along[-1] if extend and distance > along[-1] else 0.0
    distance = min(max(distance, 0.0), along[-1])
    k = min(max(bisect.bisect_right(along, distance) - 1, 0), len(points) - 2)
    span = along[k + 1] - along[k]
    t = 0.0 if span <= 0 else (distance - along[k]) / span
    a, b = points[k], points[k + 1]
    x, y, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + lift, a[2] + (b[2] - a[2]) * t
    if beyond:
        k = len(points) - 1
        while k > 0 and math.hypot(points[k][0] - points[k - 1][0], points[k][2] - points[k - 1][2]) <= 1e-9:
            k -= 1
        if k > 0:
            dx, dz = points[k][0] - points[k - 1][0], points[k][2] - points[k - 1][2]
            length = math.hypot(dx, dz)
            x, z = x + dx / length * beyond, z + dz / length * beyond
    return x, y, z


def follow_rail(kfs: bytes, key: int, rail, intro: bool) -> bytes:
    """A camera file with the path of ``key`` laid along ``rail`` (resources/relocate.camera_rail:
    the car's road at the level's place), keeping its number of keyframes and their times.

    The intro (``intro`` True) flies along the road from BEHIND_CAR units behind the car to
    BEFORE_JUNCTION units before the junction (at most MAX_SPEED units a second: from a far start
    it begins nearer the junction), rising from 5 to 8 units over the road, at an even speed over
    the intro's own times; each keyframe looks 40 units ahead along the road and the last ones at
    the junction. Every keyframe but the last moves on smoothly to the next (the last keeps its
    flags, which end the intro); all take the field of view the level's intro used most. The score
    camera runs along the road from 160 units before the junction to 100 past it, 7 units over the
    road; the game reads only these points and looks along them itself. Where the rail's
    clearances show a bridge over the road, the keyframes on either side of it fly lower, HEADROOM
    units under the bridge's road (LOWEST over their own at least)."""
    points, start, junction, *rest = rail
    clearances = rest[0] if rest else None
    if len(points) < 2:
        raise ValueError("The road for the cameras is too short.")
    along = _rail_along(points)
    begin, frames = _frames(kfs, key)
    data = bytearray(kfs)
    times = [struct.unpack_from("<f", kfs, begin + FRAME * k)[0] for k in range(frames)]
    duration = times[-1] - times[0]
    last = max(junction - BEFORE_JUNCTION, 10.0)
    first = min(max(0.0, start - BEHIND_CAR), last - 10.0)
    if duration > 0 and last - first > MAX_SPEED * duration:
        first = last - MAX_SPEED * duration
    score_from = max(0.0, junction - SCORE_SPAN[0])
    score_to = min(along[-1], junction + SCORE_SPAN[1])
    if intro:
        shares = [(t - times[0]) / duration if duration > 0 else k / max(1, frames - 1) for k, t in enumerate(times)]
        distances = [first + (last - first) * s for s in shares]
        lifts = [INTRO_HEIGHT[0] + (INTRO_HEIGHT[1] - INTRO_HEIGHT[0]) * s for s in shares]
    else:
        distances = [score_from + (score_to - score_from) * k / max(1, frames - 1) for k in range(frames)]
        lifts = [SCORE_HEIGHT] * frames
    if clearances:
        for k in range(frames):
            low, high = distances[max(k - 1, 0)] - RAIL_STEP_MARGIN, distances[min(k + 1, frames - 1)] + RAIL_STEP_MARGIN
            room = min((c for c, a in zip(clearances, along) if c is not None and low <= a <= high), default=None)
            if room is not None:
                lifts[k] = min(lifts[k], max(LOWEST, room - HEADROOM))
    fov = collections.Counter(kfs[begin + FRAME * k + 0x19] for k in range(frames)).most_common(1)[0][0]
    for k in range(frames):
        at = begin + FRAME * k
        distance = distances[k]
        camera = _rail_point(points, along, distance, lifts[k])
        if intro:
            target = _rail_point(points, along, min(distance + LOOK_AHEAD, junction), 1.5)
            if k < frames - 1:
                struct.pack_into("<I", data, at + 0x14, SMOOTH)
            data[at + 0x19] = fov
        else:
            target = _rail_point(points, along, distance + LOOK_AHEAD, lifts[k] - 4.0, extend=True)
        look = [b - a for a, b in zip(camera, target)]
        if not any(abs(c) > 1e-6 for c in look):
            look = [b - a for a, b in zip(_rail_point(points, along, distance - 1.0), _rail_point(points, along, distance))]
        struct.pack_into("<3fI", data, at + 4, *camera, look_rotation(look))
    return bytes(data)


def _spread(points, frames: int) -> list[tuple[int, float]]:
    """``frames`` places along the line through ``points``, as (stretch, share of it): one at every
    point, and the ones left over where the line has the longest way without one."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    parts = [1] * len(lengths)
    for _ in range(frames - len(points)):
        longest = max(range(len(lengths)), key=lambda k: lengths[k] / parts[k])
        parts[longest] += 1
    places = [(k, n / count) for k, count in enumerate(parts) for n in range(count)]
    return places + [(len(lengths) - 1, 1.0)]


def check_drawn(points, frames: int) -> None:
    """Raise ValueError when ``points`` (CameraPoint) cannot make a path of ``frames`` keyframes."""
    if not 2 <= len(points) <= frames:
        raise ValueError(f"Draw between 2 and {frames} camera points: this level's path has {frames} keyframes.")
    for point in points:
        if len(point.position) != 3 or not all(math.isfinite(v) for v in point.position):
            raise ValueError("A camera point must be three finite numbers.")
        if point.look not in LOOKS:
            raise ValueError(f"A camera point looks {', '.join(LOOKS[:-1])} or {LOOKS[-1]}.")
    if any(math.dist(a.position, b.position) < 0.5 for a, b in zip(points, points[1:])):
        raise ValueError("Two camera points in a row are at the same place.")
    if sum(math.dist(a.position, b.position) for a, b in zip(points, points[1:])) < SHORTEST_DRAWN:
        raise ValueError(f"The camera path is too short (at least {SHORTEST_DRAWN:.0f} units).")


def draw_path(kfs: bytes, key: int, drawn, intro: bool, crash, car) -> bytes:
    """A camera file with the path of ``key`` laid through ``drawn`` (CameraPoint, in the order the
    camera flies), keeping its number of keyframes: one at every drawn point, the others between them.

    The intro flies at an even speed from its first time to its last, so the times between them
    change. Each keyframe looks where its point says: LOOK_AHEAD units further along the path, at
    ``crash`` (the centre of the crash area) or at ``car`` (the player's car), without roll; between two
    points the look turns from one to the other, the shorter way round. Flags and field of view are
    follow_rail's. The score camera gets only the points: the game looks along them itself.
    The game flies the path as it is (a play test showed it)."""
    begin, frames = _frames(kfs, key)
    check_drawn(drawn, frames)
    line = [tuple(map(float, point.position)) for point in drawn]
    along = [0.0]
    for a, b in zip(line, line[1:]):
        along.append(along[-1] + math.dist(a, b))

    def on_line(distance):
        if distance >= along[-1]:   # past its end, straight on
            k, beyond = len(line) - 2, distance - along[-2]
        else:
            k = max(0, bisect.bisect_right(along, distance) - 1)
            beyond = distance - along[k]
        a, b = line[k], line[k + 1]
        return tuple(a[i] + (b[i] - a[i]) * beyond / (along[k + 1] - along[k]) for i in range(3))

    def direction(camera, distance, look):
        """(turn, tilt) of the way from ``camera`` to what ``look`` says."""
        if look == "ahead" or not intro:
            target = on_line(distance + LOOK_AHEAD)
            target = (target[0], target[1] - 4.0, target[2])
        else:
            target = tuple(a + b for a, b in zip(crash if look == "crash" else car, (0.0, 1.5, 0.0)))
        x, y, z = (b - a for a, b in zip(camera, target))
        if math.hypot(x, y, z) < 1e-3:   # on top of what it looks at
            return direction(camera, distance, "ahead")
        return math.atan2(x, z), math.atan2(y, math.hypot(x, z))

    data = bytearray(kfs)
    first, seconds = struct.unpack_from("<f", kfs, begin)[0], duration(kfs, key)
    fov = collections.Counter(kfs[begin + FRAME * k + 0x19] for k in range(frames)).most_common(1)[0][0]
    for k, (stretch, share) in enumerate(_spread(line, frames)):
        at = begin + FRAME * k
        distance = along[stretch] + (along[stretch + 1] - along[stretch]) * share
        camera = on_line(distance) if k < frames - 1 else line[-1]
        turn, tilt = direction(camera, distance, drawn[stretch].look)
        to_turn, to_tilt = direction(camera, distance, drawn[stretch + 1].look)
        turn += math.remainder(to_turn - turn, math.tau) * share
        tilt += (to_tilt - tilt) * share
        look = (math.sin(turn) * math.cos(tilt), math.sin(tilt), math.cos(turn) * math.cos(tilt))
        if intro:
            if k < frames - 1:
                struct.pack_into("<I", data, at + 0x14, SMOOTH)
                struct.pack_into("<f", data, at, first + seconds * distance / along[-1])
            data[at + 0x19] = fov
        struct.pack_into("<3fI", data, at + 4, *camera, look_rotation(look))
    return bytes(data)


def draw_level_cameras(root: Path, event_key: str, level: int, drawn: DrawnCameras, files: dict | None = None) -> dict:
    """The camera files (relative path -> bytes) of the paths ``drawn`` has: INTRO.KFS for its intro,
    AFTER.KFS for its score camera. ``files`` holds versions already edited."""
    result = {}
    for rel, key, path, intro in ((INTRO, encode_identifier(event_key), drawn.intro, True),
                                  (AFTER, after_key(level), drawn.score, False)):
        if not path:
            continue
        data = files[rel] if files and rel in files else (Path(root) / rel).read_bytes()
        try:
            result[rel] = draw_path(data, key, path, intro, drawn.crash, drawn.car)
        except ValueError as exc:
            raise ValueError(f"{'Intro' if intro else 'Score'} camera: {exc}") from exc
    return result


def rail_level_cameras(root: Path, event_key: str, level: int, rail, files: dict | None = None) -> dict:
    """INTRO.KFS and AFTER.KFS (relative path -> bytes) with the level's two paths laid along
    ``rail`` (follow_rail). ``files`` holds versions already edited for other levels."""
    result = {}
    for rel, key, intro in ((INTRO, encode_identifier(event_key), True), (AFTER, after_key(level), False)):
        data = files[rel] if files and rel in files else (Path(root) / rel).read_bytes()
        try:
            data = follow_rail(data, key, rail, intro)
        except ValueError as exc:
            raise ValueError(f"{Path(rel).name}: {exc}") from exc
        result[rel] = data
    return result


def move_level_cameras(root: Path, event_key: str, level: int, movers, files: dict | None = None) -> dict:
    """INTRO.KFS and AFTER.KFS (relative path -> bytes) with the level's two paths moved by
    each of ``movers`` in turn. ``files`` holds versions already edited for other levels;
    the game folder gives the rest."""
    result = {}
    for rel, key in ((INTRO, encode_identifier(event_key)), (AFTER, after_key(level))):
        data = files[rel] if files and rel in files else (Path(root) / rel).read_bytes()
        try:
            for mover in movers:
                data = move_camera(data, key, mover)
        except ValueError as exc:
            raise ValueError(f"{Path(rel).name}: {exc}") from exc
        result[rel] = data
    return result
