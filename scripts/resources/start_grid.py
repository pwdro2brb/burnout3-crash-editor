"""Start, pickups and ramps of a Crash event (resource 0 of its descriptor).

Evidence (USA disc, all 100 Crash events; see docs/event-structure.md):

* Resource 0 is 0x800 bytes in every event. Transform 0 (right, up, at,
  position rows of 16 bytes) is where the player's car starts, facing ``at``.
* ``+0x3E0`` and ``+0x3E4`` are offsets (from resource 0) of two lists; the
  game adds the load address to them (FUN_003a20e0). The first list always
  starts at 0x400 and holds ``+0x3F8`` **pickups** of 0x20 bytes: position, a
  zero, then a code. The event loader (FUN_0014f050) creates a pickup when the
  code's second byte (a mask of Crash modes) matches the mode being played,
  using the model named by the low byte: ``pickup_boost``, ``pickup_score01``
  … ``pickup_stealer`` (pointer table at 0x488080). In a normal Crash session
  exactly the pickups with mask bit 1 were created, and they float about 1.8
  units above the road.
* The second list follows the pickups and holds ``+0x3FC`` **ramps** of 0x50
  bytes: a transform and a variant word (0–3), which gives the ramp its size
  (RAMP_SIZES, from FUN_003a1eb0). The game's own 81 ramps stand on the road,
  up to 13 units beside a lane and up to 42 degrees off its direction. Only the
  players' cars look for a ramp (FUN_003a1d10: the nearest one within 20 units).
  A ramp in the air stops nobody: in the game a car drives under one raised 1 unit
  or more, and drives on one it comes down on after a jump.
* Pickups float anywhere: 5 % of the original ones hang 7 to 20 units over the road,
  where a car flies off a ramp or a drop.
* The loader keeps room for 20 pickups and 5 ramps (object arrays at +0x000
  and +0x140 of its state), and the lists must stay inside the 0x800 bytes.

Each start transform also holds, at +0x40, the streaming section the car starts in
(resources/stream_sections.py): the game loads the map around that section. Moving
the start into another section without changing it leaves the car above an empty map,
which is what a play test of levels moved to new junctions showed. ``section`` is that
number; when the start changes section, writing a grid writes the new section into all six.

Transform 1 is where the **second player's car** starts in Team Crush and Double Impact
(``second``); in every event transforms 2-5 repeat it. ``place_start`` carries it along with
the first car; resources/second_start.py finds it a place on the road of a new start.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import math
import struct

from resources.event_places import event_resources

GRID_SIZE = 0x800
TRANSFORMS, TRANSFORM_SIZE, SECTION = 6, 0x50, 0x40
LIST_BEGIN, LIST_END = 0x3E0, 0x3E4
PICKUP_COUNT, RAMP_COUNT = 0x3F8, 0x3FC
FIRST_PICKUP = 0x400
PICKUP_SIZE, RAMP_SIZE = 0x20, 0x50
MAX_PICKUPS_PER_MODE = 20   # the loader's pickup object array (0x140 bytes of 0x10)
MAX_RAMPS = 5               # the loader's ramp object array (0x248 bytes of 0x70)
PICKUP_HEIGHT = 1.8         # median height of the original pickups above the road centre
KINDS = ("Boost", "Cash (small)", "Cash (medium)", "Cash (large)", "Skull multiplier",
         "Multiplier x2", "Multiplier x4", "Gamebreaker", "Stealer")
MODEL_NAMES = ("pickup_boost", "pickup_score01", "pickup_score02", "pickup_score03",
               "pickup_multiplier_skull", "pickup_multiplierx2", "pickup_multiplierx4",
               "pickup_gamebreaker", "pickup_stealer")
RAMP_KINDS = ("Low", "Tall", "High right side", "High left side")
# Length, width, and how high the left and the right side end, as the driver sees them.
RAMP_SIZES = ((8.0, 6.0, 1.2, 1.2), (12.0, 8.0, 3.0, 3.0), (14.0, 5.1, 1.0, 3.2), (14.0, 5.1, 3.2, 1.0))
LOWEST, HIGHEST = -3.0, 60.0                      # heights over the road to choose (the game's own: -0.4 to 20.2)
NORMAL_MODE = 1                                   # the mode a normal Crash session uses
MODES = {1: "normal Crash", 2: "other mode A", 4: "other mode B"}


Vector = tuple[float, float, float]


@dataclass(frozen=True)
class Pickup:
    kind: int
    modes: int
    position: Vector

    @property
    def label(self) -> str:
        return KINDS[self.kind] if 0 <= self.kind < len(KINDS) else f"kind {self.kind}"


@dataclass(frozen=True)
class Ramp:
    right: Vector
    up: Vector
    at: Vector
    position: Vector
    variant: int = 0

    @property
    def label(self) -> str:
        return RAMP_KINDS[self.variant] if 0 <= self.variant < len(RAMP_KINDS) else f"kind {self.variant}"

    @property
    def size(self) -> tuple[float, float, float, float]:
        """Its entry in RAMP_SIZES."""
        return RAMP_SIZES[self.variant if 0 <= self.variant < len(RAMP_SIZES) else 0]


@dataclass(frozen=True)
class Car:
    """Where a car starts: the rows of its transform."""
    right: Vector
    up: Vector
    at: Vector
    position: Vector


@dataclass(frozen=True)
class StartGrid:
    right: Vector
    up: Vector
    at: Vector
    position: Vector
    pickups: tuple[Pickup, ...] = ()
    ramps: tuple[Ramp, ...] = field(default_factory=tuple)
    section: int = 0
    second: Car | None = None   # the second player's car (None: not read, it goes along with the first)

    def in_mode(self, mode: int = NORMAL_MODE) -> tuple[Pickup, ...]:
        return tuple(p for p in self.pickups if p.modes & mode)


def _resource(data: bytes, descriptor: int) -> tuple[int, int]:
    size, offset = event_resources(data, descriptor)[0]
    if size != GRID_SIZE or offset + size > len(data):
        raise ValueError("The event's start grid (resource 0) is not the expected 0x800 bytes.")
    return size, offset


def _vec(data, offset) -> Vector:
    return tuple(float(v) for v in struct.unpack_from("<3f", data, offset))


def _car(data, offset) -> Car:
    """The transform at ``offset``."""
    return Car(*(_vec(data, offset + row * 0x10) for row in range(4)))


def _faces(car) -> bool:
    """Whether the car's direction is a valid vector."""
    return 0.5 < math.sqrt(sum(v * v for v in car.at)) < 2.0


def read_grid(data: bytes, descriptor: int) -> StartGrid:
    """Start transform, pickups and ramps of the event whose descriptor is at ``descriptor``."""
    size, offset = _resource(data, descriptor)
    r = data[offset:offset + size]
    begin, end = struct.unpack_from("<2I", r, LIST_BEGIN)
    count, ramps = struct.unpack_from("<2I", r, PICKUP_COUNT)
    if (begin != FIRST_PICKUP or end != begin + count * PICKUP_SIZE
            or end + ramps * RAMP_SIZE > size or ramps > MAX_RAMPS):
        raise ValueError("The pickup and ramp lists of this event are not in the researched layout.")
    pickups = []
    for k in range(count):
        entry = begin + k * PICKUP_SIZE
        code = struct.unpack_from("<I", r, entry + 0x10)[0]
        pickups.append(Pickup(code & 0xFF, (code >> 8) & 0xFF, _vec(r, entry)))
    ramp_list = []
    for k in range(ramps):
        entry = end + k * RAMP_SIZE
        ramp_list.append(Ramp(_vec(r, entry), _vec(r, entry + 0x10), _vec(r, entry + 0x20), _vec(r, entry + 0x30),
                              struct.unpack_from("<I", r, entry + 0x40)[0]))
    second = _car(r, TRANSFORM_SIZE)
    return StartGrid(_vec(r, 0x00), _vec(r, 0x10), _vec(r, 0x20), _vec(r, 0x30), tuple(pickups), tuple(ramp_list),
                     struct.unpack_from("<I", r, SECTION)[0], second if _faces(second) else None)


def _finite(vector, what):
    if len(vector) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector):
        raise ValueError(f"The {what} must be three finite numbers.")


def validate(grid: StartGrid) -> None:
    for car, what in ((grid, "start"), (grid.second, "second car's start")):
        if car is None:
            continue
        for vector in (car.right, car.up, car.at, car.position):
            _finite(vector, what)
        if not _faces(car):
            raise ValueError(f"The {what} direction is not a valid vector.")
    if not isinstance(grid.section, int) or not 0 <= grid.section < 256:
        raise ValueError("The start's streaming section must be a number from 0 to 255.")
    for pickup in grid.pickups:
        _finite(pickup.position, "pickup position")
        if not 0 <= pickup.kind < len(KINDS):
            raise ValueError(f"Pickup kind {pickup.kind} does not exist (0 to {len(KINDS) - 1}).")
        if not 1 <= pickup.modes <= 7:
            raise ValueError("Every pickup must appear in at least one Crash mode.")
    for mode, name in MODES.items():
        shown = sum(1 for p in grid.pickups if p.modes & mode)
        if shown > MAX_PICKUPS_PER_MODE:
            raise ValueError(f"{shown} pickups in {name}: the game keeps at most {MAX_PICKUPS_PER_MODE}.")
    if len(grid.ramps) > MAX_RAMPS:
        raise ValueError(f"At most {MAX_RAMPS} ramps per event.")
    for ramp in grid.ramps:
        for vector in (ramp.right, ramp.up, ramp.at, ramp.position):
            _finite(vector, "ramp")
        if not 0 <= ramp.variant <= 0xFF:
            raise ValueError("The ramp variant must be a small number (0 to 3 in the originals).")
    if FIRST_PICKUP + len(grid.pickups) * PICKUP_SIZE + len(grid.ramps) * RAMP_SIZE > GRID_SIZE:
        raise ValueError("The pickups and ramps do not fit in the event's start grid (0x800 bytes).")


def carried(car: Car, old: StartGrid, new: StartGrid) -> Car:
    """``car`` in the same place relative to the first car (turned about the vertical) when the start ``old``
    becomes the start ``new``."""
    turn = math.atan2(new.at[0], new.at[2]) - math.atan2(old.at[0], old.at[2])
    cos_t, sin_t = math.cos(turn), math.sin(turn)

    def turned(vector):
        return vector[0] * cos_t + vector[2] * sin_t, vector[1], -vector[0] * sin_t + vector[2] * cos_t

    place = turned(tuple(a - b for a, b in zip(car.position, old.position)))
    return Car(turned(car.right), turned(car.up), turned(car.at), tuple(a + b for a, b in zip(place, new.position)))


def write_grid(data: bytes, descriptor: int, grid: StartGrid) -> bytes:
    """Track file whose event uses ``grid``; the other bytes of resource 0 are kept."""
    validate(grid)
    size, offset = _resource(data, descriptor)
    result = bytearray(data)
    base = offset
    old = read_grid(data, descriptor)

    def write_car(k, car):
        for row, vector in enumerate((car.right, car.up, car.at, car.position)):
            struct.pack_into("<3f", result, base + k * TRANSFORM_SIZE + row * 0x10, *vector)

    write_car(0, grid)
    if grid.second is not None:
        if grid.second != old.second:
            for k in range(1, TRANSFORMS):   # transforms 2-5 repeat the second car's, as in every event
                write_car(k, grid.second)
    elif (old.right, old.at, old.position) != (grid.right, grid.at, grid.position):
        for k in range(1, TRANSFORMS):
            write_car(k, carried(_car(data, base + k * TRANSFORM_SIZE), old, grid))
    if grid.section != old.section:
        # Each transform holds the section of its own spot (Danger Zone's second car sits in the
        # neighbouring section); a moved start gets its new section in all six, all in the
        # streamed window around it.
        for k in range(TRANSFORMS):
            struct.pack_into("<I", result, base + k * TRANSFORM_SIZE + SECTION, grid.section)
    old_end = FIRST_PICKUP + len(old.pickups) * PICKUP_SIZE + len(old.ramps) * RAMP_SIZE
    new_end = FIRST_PICKUP + len(grid.pickups) * PICKUP_SIZE + len(grid.ramps) * RAMP_SIZE
    result[base + FIRST_PICKUP:base + max(old_end, new_end)] = bytes(max(old_end, new_end) - FIRST_PICKUP)
    for k, pickup in enumerate(grid.pickups):
        entry = base + FIRST_PICKUP + k * PICKUP_SIZE
        struct.pack_into("<3f", result, entry, *pickup.position)
        struct.pack_into("<I", result, entry + 0x10, pickup.kind | pickup.modes << 8)
    ramps = FIRST_PICKUP + len(grid.pickups) * PICKUP_SIZE
    for k, ramp in enumerate(grid.ramps):
        entry = base + ramps + k * RAMP_SIZE
        for row, vector in enumerate((ramp.right, ramp.up, ramp.at, ramp.position)):
            struct.pack_into("<3f", result, entry + row * 0x10, *vector)
        struct.pack_into("<I", result, entry + 0x40, ramp.variant)
    struct.pack_into("<I", result, base + LIST_END, ramps)
    struct.pack_into("<I", result, base + PICKUP_COUNT, len(grid.pickups))
    struct.pack_into("<I", result, base + RAMP_COUNT, len(grid.ramps))
    result = bytes(result)
    back = _rounded(read_grid(result, descriptor))
    if (back if grid.second is not None else replace(back, second=None)) != _rounded(grid):
        raise ValueError("Re-reading the start grid did not match the request.")
    return result


def _rounded(grid: StartGrid) -> StartGrid:
    def f(vector):
        return tuple(struct.unpack("<3f", struct.pack("<3f", *vector)))
    return StartGrid(f(grid.right), f(grid.up), f(grid.at), f(grid.position),
                     tuple(replace(p, position=f(p.position)) for p in grid.pickups),
                     tuple(Ramp(f(r.right), f(r.up), f(r.at), f(r.position), r.variant) for r in grid.ramps),
                     grid.section,
                     None if (c := grid.second) is None else Car(f(c.right), f(c.up), f(c.at), f(c.position)))


def _unit(vector):
    length = math.sqrt(sum(v * v for v in vector))
    if not math.isfinite(length) or length < 1e-6:
        raise ValueError("A direction must not be zero.")
    return tuple(v / length for v in vector)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def frame(direction, *, level: bool) -> tuple[Vector, Vector, Vector]:
    """(right, up, at) with ``at`` along ``direction``; ``level`` keeps ``at`` horizontal."""
    at = list(direction)
    if level:
        at[1] = 0.0
    at = _unit(at)
    right = _cross((0.0, 1.0, 0.0), at)
    if math.sqrt(sum(v * v for v in right)) < 1e-6:
        raise ValueError("The direction cannot point straight up or down.")
    right = _unit(right)
    up = _unit(_cross(at, right))
    return right, up, at


def place_start(grid: StartGrid, point, direction, sections=None) -> StartGrid:
    """The car starts at ``point`` (a road point) facing ``direction`` (kept level).

    With ``sections`` (resources.stream_sections.read_sections of the track) the
    streaming section follows the new position, so the game loads the map there.
    The second player's car keeps its place beside the first.
    """
    right, up, at = frame(direction, level=True)
    position = tuple(float(v) for v in point)
    section = grid.section
    if sections:
        from resources.stream_sections import nearest_section
        section = nearest_section(sections, position)
    return _with_second(grid, replace(grid, right=right, up=up, at=at, position=position, section=section))


def _with_second(old: StartGrid, new: StartGrid) -> StartGrid:
    """``new`` with the second player's car of ``old`` carried along with the first."""
    return new if old.second is None else replace(new, second=carried(old.second, old, new))


def turn_around(grid: StartGrid) -> StartGrid:
    """The car starts facing the other way, and the second player's with it, on its other side."""
    return _with_second(grid, replace(grid, right=tuple(-v for v in grid.right), at=tuple(-v for v in grid.at)))


def place_second(grid: StartGrid, point, direction) -> StartGrid:
    """The second player's car starts at ``point`` (a road point) facing ``direction`` (kept level)."""
    return replace(grid, second=Car(*frame(direction, level=True), tuple(float(v) for v in point)))


def place_pickup(pickup: Pickup, point, height: float = PICKUP_HEIGHT) -> Pickup:
    """The pickup floats ``height`` above ``point`` (a road point, or one beside it at the road's height)."""
    return replace(pickup, position=(float(point[0]), float(point[1]) + height, float(point[2])))


def place_ramp(ramp: Ramp, point, direction, *, heading=None, height: float = 0.0) -> Ramp:
    """The ramp stands ``height`` over ``point``, tilted with the road that runs along ``direction`` there. It faces
    along the road or, with ``heading`` ((x, z), seen from above), that way on the same slope."""
    right, up, at = frame(direction, level=False)
    if heading is not None:
        flat = (float(heading[0]), 0.0, float(heading[1]))
        rise = sum(a * b for a, b in zip(flat, up))
        at = _unit(tuple(a - b * rise for a, b in zip(flat, up)))
        right = _unit(_cross(up, at))
    return replace(ramp, right=right, up=up, at=at,
                   position=(float(point[0]), float(point[1]) + height, float(point[2])))


def turn_ramp(ramp: Ramp, degrees: float) -> Ramp:
    """The ramp turned on its spot, to the driver's right (clockwise on the map) for positive ``degrees``."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    # (The row called right points to the driver's left: seen from above, X grows to the left when Z grows up.)
    return replace(ramp, right=_unit(tuple(r * c + a * s for r, a in zip(ramp.right, ramp.at))),
                   at=_unit(tuple(a * c - r * s for r, a in zip(ramp.right, ramp.at))))


def copy_grid(data: bytes, target: int, source: int) -> bytes:
    """Track file whose event ``target`` uses a byte copy of event ``source``'s resource 0."""
    (t_size, t_offset), (s_size, s_offset) = _resource(data, target), _resource(data, source)
    result = bytearray(data)
    result[t_offset:t_offset + t_size] = data[s_offset:s_offset + s_size]
    return bytes(result)
