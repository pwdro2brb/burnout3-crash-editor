"""Move a whole Crash level from its junction to another junction of the same track
(or, with resources/track_transfer.py, of another track, with or without Crash events), or to any
spot of a road (road_spot), since long roads such as highways have few junctions.

The level keeps its design: the car starts as far before the new junction as it
started before the old one, the pickups and ramps keep their places around the
junction (turned with the approach road) and their heights over the road, the ramps
also their places beside a lane and the angles they stand at to it, and every traffic
lane is moved onto the road that takes its place at the new junction, with the same
distances to the junction, entry points, release times and lane speeds. A pickup that hung
where no jump from a ramp takes a car (over a drop of the old place) goes to the usual height,
and one that would land far from every road, in a building or under the ground, to the nearest road.

The place a move takes to the chosen junction is the level's own (own_place): the junction or the
spot of a road, ahead of the car, where its traffic and pickups meet. In 56 of the 100 original
levels that is not the junction nearest the pickups; moved by that junction, Shut Up and Jump's
queue of cars stood 700 units from the car instead of 220 (the user's play test), and twelve
levels lost all their traffic wherever they went.

Lanes with no such road are recreated on another one: a lane through the old junction
goes onto the road through the new place that turns most like it (a road no lane uses
yet first, never the car's own road), and a lane on a road away from the junction goes
where the level's turn and shift take it, onto a road there that runs the same way.
Two lanes share a road only when no wave lists both. A lane is left out only when no
road can take it, or when the event block has no room for it (the least busy go first).
A vehicle that stands against the car's start, or so near ahead of it that the car has no room to set off
(second_start.in_the_way), in a wave that starts with the event is left out too: the game's own levels never
put one there.

The second player's car (Team Crush and Double Impact) starts beside the first on the road there, on the
nearest lane the traffic leaves free (resources/second_start.py).

The car must start and drive inside the roads the game leaves open (resources/track_walls.py):
the game closes the roads a track does not use with glowing barriers, and a level moved onto such a
road starts behind one or drives into one. With the track's walls, only roads from which the start
and the drive to the junction lie in the open area, and from whose start the car has STRAIGHT_AHEAD
units of straight road before a wall (or the whole drive), are used (ASSUMPTION A-0003).

Behind the start the game puts a red barrier, behind the car as the race route runs. In all
100 original events the stretch of the route the game takes the car to be on runs the way the
car faces (track_walls.Walls.route_way). Where a race takes a street in both directions (Tropical
Drive) the two passes share their corners, the game's single-precision rounding decides which one
it takes, and the barrier stands in front of the car when that pass runs the other way (the
user's play test of the mega test ISO: level 4 there, not level 6). With the track's walls, only
roads from whose start the route runs the car's way, at the start and around it, are used.

The car must also drive towards higher streaming section numbers (resources/stream_sections.py),
as in every original event: the game streams the sections ahead of the car's and never goes
back. With the track's sections, only roads from which the junction and the pickups are ahead
in section order, the drive to the junction goes through consecutive sections and, on a track
that does not loop, all of it stays END_MARGIN sections from the end, are used.

The cameras follow the car's road at the new place (camera_rail), or keep the level's own paths.
Those are fitted to the new road (Mover.rails, camera_paths.move_camera): turned and shifted as
one block, as before, they went through buildings and the ground (the user's play test of Marina
Mayhem). A level whose car leaves its road before the junction has no such pair of roads.

What stays where it was: the event block's other tables (+0x9C points, the 0x48-byte
per-wave records, +0xAC) and resource 0's race gates at +0x1E0.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass, replace
import math

from resources import second_start
from resources import start_grid as sg
from resources import stream_sections as ss
from resources import track_walls as tw
from resources.native_roads import direction_at, height_over_road, path_geometry, point_at_distance, project

AGAINST = ("the race route runs the other way (the game's red barrier would block the car), or the map would "
           "not load in time (the drive runs against the track's streaming sections, skips some or ends too near "
           "the end of a track that does not loop)")
BARRIER = (f"No road into this place, from far enough for the start, can take the level: on each, {AGAINST}. "
           "Choose another junction.")
WALLS = ("Every road into this place from far enough for the start meets one of the game's walls (the glowing "
         "barriers that close the roads the track does not use): the car would start behind one, drive through "
         "one or face one right after the start. Choose another junction or road spot.")
WALLED = "a wall of the game on the way or right ahead of the start"
DRIVE_STEP = 3.0        # units between the points of the drive checked against the walls

MATCH_DISTANCE = 30.0   # a lane must land within this many units of a road at the new junction
MATCH_COS = 0.7         # and run within ~45 degrees of that road's direction
LOW_PICKUP = 3.5        # a car on the road gets a pickup this high; a higher one needs a jump
JUMP_REACH = 10.0       # no jump from a ramp takes a car higher (from the tall one at 50 to 90 mph: 4 to 6 units)
BESIDE_LANE = 15.0      # a ramp keeps its place up to this far beside a lane (the original ramps: 13.2 at most)
ON_ROAD_HEIGHT = 0.25   # a ramp this near the lane's height stands on the road (roads slope across, too)
RAIL_STEP = 5.0         # units between the points of a camera rail
RAIL_BEHIND = 40.0      # a camera rail starts this far behind the car's start
RAIL_AHEAD = 150.0      # and ends this far past the junction
RAIL_ONWARD = 60.0      # past the junction the rail needs at least this much road (the score camera looks 40 ahead)
OWN_REACH = 400.0       # the level's own camera paths are fitted along the road from this far before the start to
                        # this far past the junction
LANES_APART = 13.0      # lanes side by side with at most this much between them are one street
CEILING = 4.0           # a road at least this far over a rail point is a bridge the cameras must pass under
JUNCTION_REACH = 45.0   # a road takes part in a junction when it passes this close to its centre
APPROACH_REACH = 15.0   # the car can drive in on a road that passes this close to the centre
ROLE_ANGLE = math.radians(35)  # a lane's new road must cross at about the same angle to the approach
ON_ROAD = 20.0          # a start this close to a road running its way is on that road
TURNED_IN = 0.5         # a car that left its road comes in along a road within 60 degrees of the straight line
PLACE_RADIUS = 300.0    # a level's own place lies within this of the middle of its crash area
PLACE_AHEAD = 40.0      # and at least this far ahead of the car's start


@dataclass
class Plan:
    schedule: object
    grid: object
    lane_map: dict
    dropped: list
    notes: list
    mover: object = None   # turns and moves points from the old junction to the new one
    rail: tuple = None     # (points, start, junction, clearances): the road the cameras follow there (camera_rail)


def _rotate(vector, angle):
    c, s = math.cos(angle), math.sin(angle)
    return vector[0] * c - vector[1] * s, vector[0] * s + vector[1] * c


class Mover:
    """Turn and move points from the old junction to the new one (seen from above).

    ``rails``: the car's road at the old place and at the new one (camera_rail, then street_sides), along which
    the level's own camera paths are fitted (camera_paths.move_camera); None when the car's way at the old place
    is not one road."""

    def __init__(self, old_centre, new_centre, angle, rails=None):
        self.old, self.new, self.angle, self.rails = old_centre, new_centre, angle, rails

    def point(self, p):
        x, z = _rotate((p[0] - self.old[0], p[2] - self.old[2]), self.angle)
        return (self.new[0] + x, self.new[1] + (p[1] - self.old[1]), self.new[2] + z)

    def direction(self, d):
        return _rotate(d, self.angle)


def approaches(roads, junction):
    """(path, distance at the junction, direction) for every path through ``junction``."""
    result = []
    for path in roads["paths"]:
        if path["id"] not in junction["paths"]:
            continue
        hit = project(path, junction["centre"])
        if hit and hit[1] < APPROACH_REACH:
            result.append((path, hit[0], hit[2]))
    return result


def road_spot(roads, point) -> dict:
    """A place for the level anywhere on a road, in the shape find_junctions gives junctions:
    dict(centre, paths, crossings=0, spot=True, road). ``centre`` is the centre-line point of
    the road nearest ``point`` (``road`` is its path id) and ``paths`` every road passing
    within APPROACH_REACH of it (the lanes of that road, the other way's lanes, a road
    crossing there)."""
    hit = nearest_road(roads, point)
    if hit is None:
        raise ValueError("There is no road there.")
    centre = tuple(point_at_distance(hit[0], hit[1]))
    paths = sorted(p["id"] for p in roads["paths"]
                   if (near := project(p, centre)) is not None and near[1] < APPROACH_REACH)
    return {"centre": centre, "paths": paths, "crossings": 0, "spot": True, "road": hit[0]["id"]}


def nearest_road(roads, point, direction=None, *, exclude=()):
    """(path, distance, gap) of the road nearest ``point`` (optionally running along ``direction``)."""
    best = None
    for path in roads["paths"]:
        if path["id"] in exclude:
            continue
        hit = project(path, point)
        if hit is None:
            continue
        distance, gap, along = hit
        if direction is not None and along[0] * direction[0] + along[1] * direction[1] < MATCH_COS:
            continue
        if best is None or gap < best[2]:
            best = (path, distance, gap)
    return best


def _first_pass(path, start, point):
    """(distance, gap) where ``path`` first passes within JUNCTION_REACH of ``point`` after its distance
    ``start`` (a race route can pass a place more than once), or its nearest point after ``start``."""
    centers, distances = path_geometry(path)
    best = None
    for k in range(len(centers) - 1):
        length = distances[k + 1] - distances[k]
        if distances[k + 1] <= start or length <= 0.0:
            continue
        a, b = centers[k], centers[k + 1]
        dx, dz = b[0] - a[0], b[2] - a[2]
        length2 = dx * dx + dz * dz
        if length2 <= 1e-12:
            continue
        t = ((point[0] - a[0]) * dx + (point[2] - a[2]) * dz) / length2
        t = max(0.0, (start - distances[k]) / length, min(1.0, t))
        gap = math.hypot(a[0] + t * dx - point[0], a[2] + t * dz - point[2])
        if best is not None and best[1] <= JUNCTION_REACH < gap:
            break
        if best is None or gap < best[1]:
            best = (distances[k] + t * length, gap)
    return best


def _car_roads(roads, grid):
    """(gap, path, distance) of every road the car's start is on: within ON_ROAD of it and running its way."""
    result = []
    for path in roads["paths"]:
        hit = project(path, grid.position)
        if hit is not None and hit[1] <= ON_ROAD and hit[2][0] * grid.at[0] + hit[2][1] * grid.at[2] >= MATCH_COS:
            result.append((hit[1], path, hit[0]))
    return result


def _along(car_roads, point):
    """(path, distance at the start, distance at ``point``) of the one of ``car_roads`` that passes ``point``
    ahead of the start, or None."""
    best = None
    for gap, path, at in car_roads:
        there = _first_pass(path, at, point)
        if (there is not None and there[1] <= JUNCTION_REACH and there[0] > at
                and (best is None or gap + there[1] < best[0])):
            best = (gap + there[1], path, at, there[0])
    return best[1:] if best is not None else None


def _drive(roads, grid, place):
    """(how far the car drives from its start to ``place``, the direction it comes in).

    Along the road it starts on, when that road passes the place ahead of it. Otherwise the car turns on
    its way, or the level starts off the roads (a car park, a jump over a wall): the distance is then the
    straight one, and the car comes in along the road there that runs most like the straight line, or along
    that line when every road there runs across it (a car that jumps onto a highway)."""
    start, centre = grid.position, place["centre"]
    drive = _along(_car_roads(roads, grid), centre)
    if drive is not None:
        path, at, cross = drive
        return cross - at, direction_at(path, cross)
    dx, dz = centre[0] - start[0], centre[2] - start[2]
    straight = math.hypot(dx, dz)
    if straight < 1e-6:
        return 0.0, (grid.at[0], grid.at[2])
    way = (dx / straight, dz / straight)
    cos, direction = TURNED_IN, way
    for path in roads["paths"]:
        hit = project(path, centre)
        if hit is None or hit[1] > JUNCTION_REACH:
            continue
        along = hit[2][0] * way[0] + hit[2][1] * way[1]
        if abs(along) > cos:
            cos, direction = abs(along), tuple(math.copysign(1.0, along) * d for d in hit[2])
    return straight, direction


def own_place(schedule, grid, roads, junctions, centre):
    """The place a level is built around, which a move takes to the chosen one: a junction of ``junctions``
    (find_junctions of its track) or the spot of a road (road_spot). None when there is neither.

    ``centre`` is the middle of its pickups. Many levels are not built around the junction nearest to it: the
    car starts past that junction and crashes on the road after it (Shut Up and Jump), turns into a highway or
    jumps onto one. Moved by that junction, their traffic ended up hundreds of units from the car, or left out.
    The place must be ahead of the car, and is the one that best joins the level's parts: the share of its
    vehicles whose lanes pass there counts most, then how near the middle of the pickups and the nearest of
    them are. Junctions go before road spots, since a level is mostly moved to a junction, and places on the
    car's own road and near its start before others: more junctions have a road long enough for the drive."""
    flat = lambda a, b: math.hypot(a[0] - b[0], a[2] - b[2])  # noqa: E731
    nearest = min(junctions, key=lambda j: math.dist(j["centre"], centre)) if junctions else None
    crash = nearest_road(roads, centre) if (roads or {}).get("paths") else None
    if crash is None:
        return nearest
    paths = {p["id"]: p for p in roads["paths"]}
    busy = collections.Counter()
    for wave in schedule.waves if schedule is not None else ():
        for lane in wave.lanes:
            busy[schedule.lane_path(lane)] += len(lane.vehicles)
    total = sum(busy.values())
    spots = [point_at_distance(crash[0], crash[1])]   # on the road nearest the middle, then on each lane's road
    for road in sorted(busy.keys() & paths.keys()):
        hit = project(paths[road], centre)
        spot = point_at_distance(paths[road], hit[0]) if hit is not None else None
        if spot is not None and all(flat(spot, other) > 2.0 for other in spots):
            spots.append(spot)
    car_roads = _car_roads(roads, grid)
    pickups = [p.position for p in grid.pickups] or [centre]
    best = None
    for place in [*junctions, *spots]:
        junction = isinstance(place, dict)
        at = place["centre"] if junction else place
        if flat(at, centre) > PLACE_RADIUS:
            continue
        drive = _along(car_roads, at)
        lead = drive[2] - drive[1] if drive is not None else flat(at, grid.position)
        ahead = (at[0] - grid.position[0]) * grid.at[0] + (at[2] - grid.position[2]) * grid.at[2] > 0.0
        if lead < PLACE_AHEAD or not (drive is not None or ahead):
            continue
        passing = 0
        for road in busy.keys() & paths.keys():
            hit = project(paths[road], at)
            passing += busy[road] if hit is not None and hit[1] <= JUNCTION_REACH else 0
        near = sorted(flat(p, at) for p in pickups)[:3]
        score = ((passing / total if total else 0.0) - flat(at, centre) / 450.0 - sum(near) / len(near) / 300.0
                 - lead / 2500.0 + (0.2 if junction else 0.0) + (0.05 if drive is not None else 0.0))
        if best is None or score > best[0] + 1e-9:
            best = (score, place)
    if best is None:
        return nearest or road_spot(roads, centre)
    return best[1] if isinstance(best[1], dict) else road_spot(roads, best[1])


def _mover(option, old_dir, old_junction, new_junction):
    new_dir = option[2]
    angle = math.atan2(new_dir[1], new_dir[0]) - math.atan2(old_dir[1], old_dir[0])
    return Mover(old_junction["centre"], new_junction["centre"], angle)


def _reaches(sections, grid, option, lead, mover) -> bool:
    """Whether, starting on ``option``, the drive to the junction and the pickups lie in the start's section or
    after it, and the drive goes through consecutive sections, as in every original event."""
    path, cross, _ = option
    steps = max(1, int(lead // 10.0))
    drive = [point_at_distance(path, cross - lead * (1.0 - k / steps)) for k in range(steps + 1)]
    pickups = [mover.point(p.position) for p in grid.pickups]
    start_section = ss.nearest_section(sections, drive[0])
    return (not ss.out_of_reach(sections, start_section, drive + pickups)
            and not ss.skips(sections, start_section, drive) and not ss.near_end(sections, drive + pickups))


def _with_route(walls, option, lead) -> bool:
    """Whether the race route runs the car's way where it starts on ``option``, at the start and around it
    (track_walls.Walls.route_ways; see the module notes)."""
    path, cross, _ = option
    heading = direction_at(path, cross - lead)
    return all(way is None or way[0] * heading[0] + way[1] * heading[1] > 0.0
               for way in walls.route_ways(point_at_distance(path, cross - lead)))


def _ahead(sections, walls, grid, option, lead, mover) -> bool:
    """Whether from ``option`` the game's red barrier stays behind the car and the streamed sections
    hold the drive: the route runs the car's way (with ``walls``) and _reaches (with ``sections``)."""
    return ((walls is None or _with_route(walls, option, lead))
            and (not sections or _reaches(sections, grid, option, lead, mover)))


def _clear(walls, option, lead) -> tuple[bool, float]:
    """Whether, starting on ``option``, the car starts and drives in the open area of the track
    (``walls`` from track_walls.read_walls) up to SPOT_MARGIN before the junction and has
    STRAIGHT_AHEAD units of straight road (or the whole drive) before a wall; and that straight run."""
    path, cross, _ = option
    start = cross - lead
    distance = start
    while True:   # the start, then every DRIVE_STEP units up to SPOT_MARGIN before the junction
        if not walls.open_across(point_at_distance(path, distance), direction_at(path, distance)):
            return False, 0.0
        distance += DRIVE_STEP
        if distance > cross - tw.SPOT_MARGIN:
            break
    run = walls.straight_run(point_at_distance(path, start), direction_at(path, start))
    return run >= min(tw.STRAIGHT_AHEAD, lead - tw.SPOT_MARGIN), run


def entry_roads(grid, roads, old_junction, new_junction, sections=None, *, new_roads=None, walls=None
                ) -> list[tuple[int, float, bool, bool]]:
    """(path id, length before the junction, reaches, clear) of each road the car can start on to drive into
    ``new_junction``.

    ``reaches`` is False when, from that road, the race route runs the other way at the start (with
    ``walls``), the junction or a pickup would lie behind the start's streaming section, the drive
    would skip sections or end too near the end of a track that does not loop (with ``sections``).
    ``clear`` is False when, from that road, the car would start behind one of the game's walls,
    drive through one or face one right after the start (always True without ``walls``, from
    track_walls.read_walls of the track ``new_junction`` is on).
    ``new_roads`` are the roads of another track that ``new_junction`` and ``sections`` belong to.
    """
    lead, old_dir = _drive(roads, grid, old_junction)
    result = []
    for option in approaches(new_roads or roads, new_junction):
        if option[1] - lead > 5.0:
            ok = _ahead(sections, walls, grid, option, lead, _mover(option, old_dir, old_junction, new_junction))
            clear = walls is None or _clear(walls, option, lead)[0]
            result.append((option[0]["id"], option[1], ok, clear))
    return result


def _length(path):
    return (path.get("control_distances") or [0.0])[-1]


def _lanes_on(schedule, road):
    return [lane for wave in schedule.waves for lane in wave.lanes if schedule.lane_path(lane) == road]


def _outside(schedule, road, offset, length):
    """How many vehicles standing on ``road``'s lanes would stand past either end of a road of
    ``length`` once moved by ``offset``."""
    return sum(1 for lane in _lanes_on(schedule, road) for v in lane.vehicles[:lane.initial]
               if not 0.0 <= v.distance + offset <= length)


def _anchor(schedule, road):
    """Where ``road``'s lanes have their traffic: the middle distance of the vehicles standing
    on it, or of the lane entries when every vehicle drives in later."""
    lanes = _lanes_on(schedule, road)
    spots = sorted(v.distance for lane in lanes for v in lane.vehicles[:lane.initial]) or sorted(
        lane.entry for lane in lanes)
    return spots[len(spots) // 2]


def _clearances(roads, points, cell=20.0):
    """For each of ``points``, how far over it the lowest road surface at least CEILING higher lies
    (a bridge or an upper level; None where there is none). A road covers its half-width around its
    centre line (the median of its preview samples; 5 units without them)."""
    xs, zs = [p[0] for p in points], [p[2] for p in points]
    box = (min(xs) - 50.0, max(xs) + 50.0, min(zs) - 50.0, max(zs) + 50.0)
    cells = collections.defaultdict(list)
    for path in roads["paths"]:
        centers = path.get("control_centers") or []
        widths = sorted(math.dist(a, b) / 2 for a, b in zip(path.get("left") or [], path.get("right") or []))
        half = widths[len(widths) // 2] if widths else 5.0
        for a, b in zip(centers, centers[1:]):
            low_x, high_x, low_z, high_z = min(a[0], b[0]), max(a[0], b[0]), min(a[2], b[2]), max(a[2], b[2])
            if high_x < box[0] or low_x > box[1] or high_z < box[2] or low_z > box[3]:
                continue
            for cx in range(int((low_x - half) // cell), int((high_x + half) // cell) + 1):
                for cz in range(int((low_z - half) // cell), int((high_z + half) // cell) + 1):
                    cells[(cx, cz)].append((a, b, half))
    result = []
    for p in points:
        lowest = None
        for a, b, half in cells.get((int(p[0] // cell), int(p[2] // cell)), ()):
            ex, ez = b[0] - a[0], b[2] - a[2]
            length2 = ex * ex + ez * ez
            t = 0.0 if length2 <= 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * ex + (p[2] - a[2]) * ez) / length2))
            if math.hypot(a[0] + t * ex - p[0], a[2] + t * ez - p[2]) > half:
                continue
            gap = a[1] + t * (b[1] - a[1]) - p[1]
            if gap >= CEILING and (lowest is None or gap < lowest):
                lowest = gap
        result.append(lowest)
    return tuple(result)


def street_sides(roads, points, reach=40.0):
    """For each of ``points`` of a rail (camera_rail), the offsets (lowest, highest) of the outermost lanes of
    its street: the lanes side by side with it, either way, at about its height. An offset is positive on the
    side a turn from +x to +z goes to, seen along the rail; the rail's own lane is at 0."""
    cells = collections.defaultdict(list)
    for path in roads["paths"]:
        centers = path.get("control_centers") or []
        for a, b in zip(centers, centers[1:]):
            for cx in range(int(min(a[0], b[0]) // reach), int(max(a[0], b[0]) // reach) + 1):
                for cz in range(int(min(a[2], b[2]) // reach), int(max(a[2], b[2]) // reach) + 1):
                    cells[(cx, cz)].append((a, b))
    result = []
    for k, p in enumerate(points):
        before, after = points[max(k - 1, 0)], points[min(k + 1, len(points) - 1)]
        dx, dz = after[0] - before[0], after[2] - before[2]
        length = math.hypot(dx, dz) or 1.0
        dx, dz = dx / length, dz / length
        offsets = set()
        cx, cz = int(p[0] // reach), int(p[2] // reach)
        for a, b in (pair for i in (-1, 0, 1) for j in (-1, 0, 1) for pair in cells.get((cx + i, cz + j), ())):
            ex, ez = b[0] - a[0], b[2] - a[2]
            length2 = ex * ex + ez * ez
            if length2 <= 1e-12 or abs(ex * dx + ez * dz) < 0.9 * math.sqrt(length2):
                continue
            t = max(0.0, min(1.0, ((p[0] - a[0]) * ex + (p[2] - a[2]) * ez) / length2))
            x, z = a[0] + t * ex - p[0], a[2] + t * ez - p[2]
            if abs(x * dx + z * dz) <= RAIL_STEP / 2 and abs(a[1] + t * (b[1] - a[1]) - p[1]) < CEILING:
                offsets.add(z * dx - x * dz)
        low = high = 0.0
        for offset in sorted(o for o in offsets if o > 0.0):
            high = offset if offset - high <= LANES_APART else high
        for offset in sorted((o for o in offsets if o < 0.0), reverse=True):
            low = offset if low - offset <= LANES_APART else low
        result.append((low, high))
    return tuple(result)


def camera_rail(roads, path, start, cross, junction, direction, behind=RAIL_BEHIND, ahead=RAIL_AHEAD):
    """The road the intro and score cameras follow at a level's place: (points, start, junction, clearances).

    ``points`` are road centre points every RAIL_STEP units along the car's road ``path``, from
    ``behind`` units before the car's start (``start``, a distance along ``path``) to ``ahead``
    units past ``junction`` (whose distance along ``path`` is ``cross``); ``start`` and ``junction``
    in the result are their distances along the rail (horizontal). Where the car's road ends less
    than RAIL_ONWARD units past the junction, the rail turns there onto the road out of the junction
    that keeps closest to ``direction`` (the car's heading at the junction), if one turns less than
    about 120 degrees. ``clearances`` (_clearances) say where a bridge passes over the rail.
    """
    end = min(_length(path), cross + ahead)
    first = max(0.0, start - behind)
    marks = (start, cross, end)
    steps = (first + RAIL_STEP * k for k in range(int((end - first) // RAIL_STEP) + 1))
    distances = sorted({*(d for d in steps if all(abs(d - m) > 1e-6 for m in marks)), *marks})
    points = [tuple(point_at_distance(path, d)) for d in distances]
    marks = [distances.index(start), distances.index(cross)]
    if _length(path) - cross < RAIL_ONWARD:
        best = None
        for other, at, along in approaches(roads, junction):
            if other["id"] == path["id"]:
                continue
            for sign, room in ((1.0, _length(other) - at), (-1.0, at)):
                keep = sign * (along[0] * direction[0] + along[1] * direction[1])
                if room >= 30.0 and keep > -0.5 and (best is None or keep > best[0]):
                    best = (keep, other, at, sign, room)
        if best is not None:
            _, other, at, sign, room = best
            points = points[:marks[1] + 1]
            steps = int(min(room, ahead) // RAIL_STEP)
            points += [tuple(point_at_distance(other, at + sign * RAIL_STEP * k)) for k in range(2, steps + 1)]
    along_rail = [0.0]
    for a, b in zip(points, points[1:]):
        along_rail.append(along_rail[-1] + math.hypot(b[0] - a[0], b[2] - a[2]))
    return tuple(points), along_rail[marks[0]], along_rail[marks[1]], _clearances(roads, points)


def _beside(roads, point, facing):
    """(point (x, y, z), direction (x, z), rise a unit) of the lane beside a ramp at ``point`` that faces along
    ``facing`` ((x, z)): the nearest one of the street that runs its way, else the nearest one, turned to run its
    way. None without roads."""
    own, other = nearest_road(roads, point, facing), nearest_road(roads, point)
    if other is None:
        return None
    hit = own if own is not None and own[2] <= other[2] + LANES_APART else other
    lane, along = point_at_distance(hit[0], hit[1]), direction_at(hit[0], hit[1])
    behind, ahead = (point_at_distance(hit[0], hit[1] + step) for step in (-2.0, 2.0))
    rise = (ahead[1] - behind[1]) / (math.hypot(ahead[0] - behind[0], ahead[2] - behind[2]) or 1.0)
    if along[0] * facing[0] + along[1] * facing[1] < 0:
        along, rise = (-along[0], -along[1]), -rise
    return lane, along, rise


def _moved_ramp(ramp, roads, new_roads, mover, walls):
    """``ramp`` at the new place: as far beside its lane, as high over the road and at the same angle to it as at the
    old one, or on the lane where the game's walls (track_walls) leave no room beside it. None without a road there."""
    facing = (ramp.at[0], ramp.at[2])
    here, there = _beside(roads, ramp.position, facing), _beside(new_roads, mover.point(ramp.position),
                                                                 mover.direction(facing))
    if there is None:
        return None
    lane, along, rise = there
    side, angle, height = 0.0, 0.0, 0.0
    if here is not None:
        point, way, _rise = here
        side = (ramp.position[0] - point[0]) * way[1] - (ramp.position[2] - point[2]) * way[0]
        angle = math.atan2(facing[1], facing[0]) - math.atan2(way[1], way[0])
        height = height_over_road(roads["paths"], ramp.position, above=-sg.LOWEST)
        if height is None or abs(height) < ON_ROAD_HEIGHT or not sg.LOWEST <= height <= JUMP_REACH:
            height = 0.0
    spot = (lane[0] + along[1] * side, lane[1], lane[2] - along[0] * side)
    if abs(side) > BESIDE_LANE or walls is not None and not walls.open_at(spot):
        spot = lane
    return sg.place_ramp(ramp, spot, (along[0], rise, along[1]), heading=_rotate(along, angle), height=height)


def relocate(schedule, grid, roads, old_junction, new_junction, approach=None, sections=None, *,
             new_roads=None, new_schedule=None, fits=None, walls=None, two_players=True) -> Plan:
    """Plan of the level moved from ``old_junction`` to ``new_junction`` (junctions from find_junctions).

    ``approach`` is the path id the car drives along into the new junction; by default
    the path through it with the longest road before the junction. ``sections`` (the
    track's streaming sections) give the start its new section, without which the game
    loads the old area and the car falls through an empty map; with them only roads from
    which the junction lies ahead in section order, through consecutive sections, are used
    (see the module notes). ``walls`` (track_walls.read_walls of the track the new junction is
    on) leave out roads from which the car would start behind one of the game's walls, drive
    through one or face one right after the start; without them the walls are not checked.

    To move the level to another track, give that track's ``new_roads`` (``new_junction``
    and ``sections`` belong to it) and ``new_schedule``, the traffic block that will hold
    the level there (resources/track_transfer.py): the lanes go to its traffic sources,
    its first wave keeps the speeds of every lane it lists, and the level's own speeds
    are set on the roads its lanes moved to.

    ``fits`` (a schedule -> bool) says whether the block that will hold the level takes the
    waves; when it does not, recreated lanes are left out, the least busy first, until it does.

    ``two_players`` is False on a track that only one player can load (track_transfer.one_player_only): the
    second player's car gets a place there too, but the notes do not name it.
    """
    paths = {p["id"]: p for p in roads["paths"]}
    target_roads = new_roads or roads
    new_paths = {p["id"]: p for p in target_roads["paths"]}
    lead, old_dir = _drive(roads, grid, old_junction)
    options = approaches(target_roads, new_junction)
    if approach is not None:
        options = [o for o in options if o[0]["id"] == approach]
    options = [o for o in options if o[1] - lead > 5.0]
    if not options:
        raise ValueError("No road leads into the new junction from far enough away for the start.")
    against = []
    if sections or walls is not None:
        reaching = [o for o in options
                    if _ahead(sections, walls, grid, o, lead, _mover(o, old_dir, old_junction, new_junction))]
        if not reaching:
            raise ValueError(BARRIER)
        longest = max(r[1] for r in reaching)
        against = [o for o in options if all(o is not r for r in reaching) and o[1] > longest]
        options = reaching
    walled, runs = [], {}
    if walls is not None:   # ASSUMPTION A-0003: the walls stand on the edges of the open area
        checked = [(o, _clear(walls, o, lead)) for o in options]
        clear = [o for o, (ok, _run) in checked if ok]
        if not clear:
            raise ValueError(WALLS)
        walled = [o for o, (ok, _run) in checked if not ok]
        runs = {id(o): run for o, (_ok, run) in checked}
        options = clear
    chosen = max(options, key=lambda o: o[1])
    path, cross, new_dir = chosen
    mover = _mover((path, cross, new_dir), old_dir, old_junction, new_junction)
    notes = [f"The car starts {lead:.0f} units before the new junction on road P{path['id']}."]
    if against:
        notes.append("Not used: " + ", ".join(f"P{o[0]['id']}" for o in against) + f" (from there {AGAINST}).")
    if walled:
        notes.append("Not used: " + ", ".join(f"P{o[0]['id']}" for o in walled) + f" ({WALLED}).")
    if walls is not None:
        notes.append(f"The drive stays inside the roads the game leaves open; the car has {runs[id(chosen)]:.0f} "
                     "units of straight road ahead of its start before the first of the game's walls.")
    else:
        notes.append("Warning: the game's walls (the glowing barriers that close roads) were not checked.")
    start_point = point_at_distance(path, cross - lead)
    heading = direction_at(path, cross - lead)
    new_grid = sg.place_start(grid, start_point, (heading[0], 0.0, heading[1]), sections)
    if sections:
        notes.append(f"The start's streaming section changes from {grid.section} to {new_grid.section}.")
    else:
        notes.append("Warning: without the track's STREAMED.DAT the start keeps its old streaming section, "
                     "so the game would not load the map at the new place.")

    pickups, lowered, brought = [], 0, 0
    for pickup in grid.pickups:
        target = mover.point(pickup.position)
        hit = nearest_road(target_roads, target)
        height = height_over_road(roads["paths"], pickup.position)
        if hit is None or height is None:
            pickups.append(replace(pickup, position=target))
            continue
        if not sg.LOWEST <= height <= (JUMP_REACH if grid.ramps else LOW_PICKUP):
            height, lowered = sg.PICKUP_HEIGHT, lowered + 1
        point = point_at_distance(hit[0], hit[1])
        if hit[2] > MATCH_DISTANCE:
            brought += 1
        else:
            point = (target[0], point[1], target[2])
        pickups.append(sg.place_pickup(pickup, point, height))
    if lowered:
        notes.append(f"{lowered} pickup{'s' if lowered > 1 else ''} hung where no jump from a ramp takes a car: "
                     f"now {'they float' if lowered > 1 else 'it floats'} {sg.PICKUP_HEIGHT} units over the road, "
                     "like most.")
    if brought:
        notes.append(f"{brought} pickup{'s' if brought > 1 else ''} would be far from every road there and "
                     f"{'go' if brought > 1 else 'goes'} to the nearest one.")
    ramps = []
    for ramp in grid.ramps:
        moved_ramp = _moved_ramp(ramp, roads, target_roads, mover, walls)
        if moved_ramp is None:
            notes.append("A ramp had no road nearby and was left out.")
        else:
            ramps.append(moved_ramp)
    new_grid = replace(new_grid, pickups=tuple(pickups), ramps=tuple(ramps))

    # Every road the waves use gets the road playing the same part at the new junction: the
    # same angle to the car's approach and the same side, so a queue waiting on the right of
    # the old junction waits on the right of the new one, as far from it as before. Only roads
    # with a traffic source in the block that will hold the level can take lanes and speeds.
    holder = new_schedule or schedule
    by_path = {}
    for source_index, source in enumerate(holder.sources):
        for slot, path_id in enumerate(source.paths):
            by_path.setdefault(path_id, (source_index, slot))
    lane_waves = collections.defaultdict(set)   # road -> the waves with a lane on it
    lane_pairs = collections.defaultdict(set)   # road -> the (source, slot) its lanes are on
    for number, wave in enumerate(schedule.waves):
        for lane in wave.lanes:
            lane_waves[schedule.lane_path(lane)].add(number)
            lane_pairs[schedule.lane_path(lane)].add((lane.source, lane.slot))
    lane_roads = set(lane_waves)
    speed_roads = {schedule.sources[item.source].paths[item.slot] for wave in schedule.waves for item in wave.speeds}
    used_roads = sorted(lane_roads | speed_roads)
    old_dir_angle = math.atan2(old_dir[1], old_dir[0])
    new_dir_angle = math.atan2(new_dir[1], new_dir[0])

    def role(path, centre, base_angle):
        hit = project(path, centre)
        if hit is None or hit[1] > JUNCTION_REACH:
            return None
        along = hit[2]
        angle = (math.atan2(along[1], along[0]) - base_angle + math.pi) % (2 * math.pi) - math.pi
        point = point_at_distance(path, hit[0])
        side = (point[0] - centre[0]) * -along[1] + (point[2] - centre[2]) * along[0]  # left/right of the centre
        return hit[0], angle, side

    new_roles = {}
    for candidate in target_roads["paths"]:
        found = role(candidate, new_junction["centre"], new_dir_angle) if candidate["id"] in by_path else None
        if found is not None:
            new_roles[candidate["id"]] = found
    lane_map, taken = {}, set()
    old_roles = {}
    for old_id in used_roads:
        if old_id in paths:
            found = role(paths[old_id], old_junction["centre"], old_dir_angle)
            if found is not None:
                old_roles[old_id] = found   # (a speed alone on a road away from the junction stays as it is)
    for old_id, (old_cross_at, angle, side) in sorted(old_roles.items(),
                                                       key=lambda kv: (kv[0] not in lane_roads, abs(kv[1][2]))):
        best = None
        for new_id, (new_cross_at, new_angle, new_side) in new_roles.items():
            if new_id in taken:
                continue
            turn = abs((new_angle - angle + math.pi) % (2 * math.pi) - math.pi)
            if turn > ROLE_ANGLE:
                continue
            score = turn * 20.0 + abs(new_side - side)
            if best is None or score < best[0]:
                best = (score, new_id, new_cross_at - old_cross_at)
        if best is not None:
            lane_map[old_id] = (best[1], best[2])
            taken.add(best[1])

    # The lanes left are recreated on other roads (see the module notes); a wave never gets two
    # lanes on one road, and the car's own road gets no lane it did not have.
    car_road, recreated, dropped = path["id"], [], []

    def timeline(road):
        """The speed the lanes on ``road`` have while each wave runs (None until a wave lists it), as
        build() carries it to their new road: a wave's first item for their (source, slot) sets it."""
        current, result = None, []
        for wave in schedule.waves:
            for item in wave.speeds:
                if (item.source, item.slot) in lane_pairs[road]:
                    current = item.speed
                    break
            result.append(current)
        return tuple(result)

    timelines = {road: timeline(road) for road in lane_roads}

    def shares(new_id, old_id):
        """Whether ``new_id`` already takes a road whose lanes cannot share it with ``old_id``'s: lanes in
        a wave that ``old_id`` has lanes in too, or at other speeds. A road has one speed at a time, so a
        queue standing still and traffic driving through cannot share one: the traffic would stand too."""
        return any(other != old_id and other in lane_roads
                   and (lane_waves[old_id] & lane_waves[other] or timelines[other] != timelines[old_id])
                   for other, (to, _) in lane_map.items() if to == new_id)

    def along_the_way(old_id):
        """The road the level's turn and shift take the lane's traffic to, running the same way."""
        anchor = _anchor(schedule, old_id)
        point = mover.point(point_at_distance(paths[old_id], anchor))
        heading = mover.direction(direction_at(paths[old_id], anchor))
        hit = nearest_road(target_roads, point, heading, exclude={car_road} | (new_paths.keys() - by_path.keys()))
        if hit is None or hit[2] > MATCH_DISTANCE or shares(hit[0]["id"], old_id):
            return None
        return hit[0]["id"], hit[1] - anchor

    busiest_first = lambda road: (-sum(len(lane.vehicles) for lane in _lanes_on(schedule, road)), road)  # noqa: E731
    for old_id in sorted(lane_roads - lane_map.keys(), key=busiest_first):
        choice = None
        if old_id in old_roles:
            old_cross_at, angle, side = old_roles[old_id]
            best = None
            for new_id, (new_cross_at, new_angle, new_side) in new_roles.items():
                if new_id == car_road or shares(new_id, old_id):
                    continue
                offset = new_cross_at - old_cross_at
                turn = abs((new_angle - angle + math.pi) % (2 * math.pi) - math.pi)
                score = (new_id in taken, _outside(schedule, old_id, offset, _length(new_paths[new_id])),
                         turn * 20.0 + abs(new_side - side))
                if best is None or score < best[0]:
                    best = (score, new_id, offset)
            choice = best[1:] if best is not None else None
        if choice is None and old_id in paths:
            choice = along_the_way(old_id)
        if choice is None:
            dropped.append(old_id)
        else:
            lane_map[old_id] = choice
            taken.add(choice[0])
            recreated.append((old_id, choice[0]))
    def build(in_place=False):
        """The waves with every lane on its new road, how many standing vehicles had no room and how
        many would stand in the way of the car's start (second_start.in_the_way: the game's own levels
        never have one there in a wave that starts with the event).

        ``in_place``: on the same track, each wave keeps its list of roads with speeds, so the
        block's writer keeps the list where it is instead of needing room for a new one: a listed
        road gets the speed of the road moved onto it, the others keep theirs."""
        waves, lost, blocking = [], 0, 0
        for number, wave in enumerate(schedule.waves):
            lanes, used = [], set()
            for lane in wave.lanes:
                mapped = lane_map.get(schedule.lane_path(lane))
                if mapped is None or mapped[0] not in by_path or by_path[mapped[0]] in used:
                    continue
                new_id, offset = mapped
                length = (new_paths[new_id].get("control_distances") or [0.0])[-1]
                source, slot = by_path[new_id]
                used.add((source, slot))
                # Vehicles standing on the road keep their distance to the junction; one that would stand
                # past either end of the new road is left out (stacking them would make them collide).
                placed = [replace(v, distance=v.distance + offset) for v in lane.vehicles[:lane.initial]]
                kept = [v for v in placed if 0.0 <= v.distance <= length]
                lost += len(placed) - len(kept)
                if wave.start <= 0.0:
                    clear = [v for v in kept if not second_start.in_the_way(
                        point_at_distance(new_paths[new_id], v.distance), start_point, heading)]
                    blocking += len(kept) - len(clear)
                    kept = clear
                timed = list(lane.vehicles[lane.initial:])
                if not kept and not timed:
                    continue
                lanes.append(replace(lane, source=source, slot=slot, initial=len(kept), vehicles=tuple(kept + timed),
                                     entry=min(max(lane.entry + offset, 0.0), length)))
            # A speed belongs to a (source, slot), not to a road: several sources can run along one
            # road at different speeds (a queue standing on one, traffic driving through on another).
            # The speeds of the lanes' own (source, slot) go with them first (they win), then those of
            # other moved roads, then the speeds of everything else as it was. On another track the
            # rest is that track's own: the first wave keeps the speeds its traffic block lists, later
            # waves change only the roads the level's lanes moved to.
            ours, others, kept = [], [], []
            for item in wave.speeds:
                road = schedule.sources[item.source].paths[item.slot]
                mapped = lane_map.get(road)
                if mapped and mapped[0] in by_path and (road not in lane_pairs
                                                        or (item.source, item.slot) in lane_pairs[road]):
                    (ours if road in lane_pairs else others).append(
                        replace(item, source=by_path[mapped[0]][0], slot=by_path[mapped[0]][1]))
                elif new_schedule is None:
                    kept.append(item)
            moved = ours + others
            if new_schedule is not None and number == 0:
                kept = list(new_schedule.waves[0].speeds)
            speeds, seen = [], set()
            if in_place and new_schedule is None:
                carried = {}
                for item in moved:
                    carried.setdefault((item.source, item.slot), item)
                for item in wave.speeds:
                    moved_here = carried.pop((item.source, item.slot), None)
                    speeds.append(item if moved_here is None else replace(item, speed=moved_here.speed))
                moved = list(carried.values())   # roads the list does not have yet
                seen = {(item.source, item.slot) for item in speeds}
            for item in moved + ([] if in_place and new_schedule is None else kept):
                if (item.source, item.slot) not in seen:
                    seen.add((item.source, item.slot))
                    speeds.append(item)
            waves.append(replace(wave, lanes=tuple(lanes), speeds=tuple(speeds)))
        return replace(holder, waves=tuple(waves)), lost, blocking

    new_schedule_out, lost_vehicles, blocking = build()
    # With no room in the block, each wave first keeps its list of lane speeds where it is; then
    # recreated lanes, which need room too, are left out, the least busy first.
    in_place = fits is not None and new_schedule is None and not fits(new_schedule_out)
    if in_place:
        new_schedule_out, lost_vehicles, blocking = build(in_place)
        notes.append("The event block has no room for new lists of lane speeds, so each wave keeps its "
                     "list: the roads the lanes moved to take their speeds, the other roads keep theirs.")
    no_room = []
    while fits is not None and recreated and not fits(new_schedule_out):
        old_id, new_id = recreated.pop()
        del lane_map[old_id]
        no_room.append((old_id, new_id))
        new_schedule_out, lost_vehicles, blocking = build(in_place)
    if recreated:
        notes.append("Lanes recreated on another road, since no road there plays their part: "
                     + ", ".join(f"P{old} -> P{new}" for old, new in recreated) + ".")
    if dropped:
        notes.append(f"Roads whose lanes no road there can take (their lanes were left out): "
                     f"{', '.join('P%d' % p for p in sorted(dropped))}.")
    if no_room:
        notes.append("The event block has no room for these recreated lanes, so they were left out: "
                     + ", ".join(f"P{old} -> P{new}" for old, new in reversed(no_room)) + ".")
        dropped = dropped + [old for old, _new in no_room]
    if lost_vehicles:
        notes.append(f"{lost_vehicles} vehicle{'s' if lost_vehicles > 1 else ''} would stand past the end of "
                     f"{'their' if lost_vehicles > 1 else 'its'} new road and {'were' if lost_vehicles > 1 else 'was'} left out.")
    if blocking:
        notes.append(f"{blocking} vehicle{'s' if blocking > 1 else ''} would stand against the car's start or right "
                     "ahead of it and " + ("were" if blocking > 1 else "was") + " left out.")
    if grid.second is not None:
        beside = second_start.find(new_grid, target_roads, new_schedule_out, walls)
        new_grid = replace(new_grid, second=beside.car)
        if two_players:
            notes.append(beside.text)
    rail = camera_rail(target_roads, path, cross - lead, cross, new_junction, new_dir)
    own = _along(_car_roads(roads, grid), old_junction["centre"])
    if own is not None:
        mover.rails = tuple(
            (*(found := camera_rail(there, *drive, junction, way, OWN_REACH, OWN_REACH)), street_sides(there, found[0]))
            for there, drive, junction, way in ((roads, own, old_junction, old_dir),
                                                (target_roads, (path, cross - lead, cross), new_junction, new_dir)))
    return Plan(new_schedule_out, new_grid, lane_map, dropped, notes, mover, rail)
