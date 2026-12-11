"""Move a whole Crash level from its junction to another junction of the same track
(or, with resources/track_transfer.py, of a track without Crash events).

The level keeps its design: the car starts as far before the new junction as it
started before the old one, the pickups and ramps keep their places around the
junction (turned with the approach road), and every traffic lane is moved onto the
road that takes its place at the new junction, with the same distances to the
junction, entry points, release times and lane speeds.

The car must also drive towards higher streaming section numbers (resources/stream_sections.py),
as in every original event: behind the start the game puts a red barrier, so a level whose
junction lies only in lower sections meets the barrier in front of the car. With the track's
sections, only roads from which the junction and the pickups are ahead in section order, and
the drive to the junction goes through consecutive sections, are used.

What stays where it was: the event block's other tables (+0x9C points, the 0x48-byte
per-wave records, +0xAC) and resource 0's race gates at +0x1E0.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass, replace
import math

from resources import start_grid as sg
from resources import stream_sections as ss
from resources.native_roads import point_at_distance

BARRIER = ("No road into this junction (from far enough for the start) runs the way the original levels do: "
           "from each, the junction lies behind the start's streaming section, where the game's red barrier "
           "would stand between the car and the junction, or the road skips streaming sections. Choose another "
           "junction.")
AGAINST = "the drive would run against the track's streaming sections (the game's red barrier) or skip some"

MATCH_DISTANCE = 30.0   # a lane must land within this many units of a road at the new junction
MATCH_COS = 0.7         # and run within ~45 degrees of that road's direction
RAIL_STEP = 5.0         # units between the points of a camera rail
RAIL_BEHIND = 40.0      # a camera rail starts this far behind the car's start
RAIL_AHEAD = 150.0      # and ends this far past the junction
RAIL_ONWARD = 60.0      # past the junction the rail needs at least this much road (the score camera looks 40 ahead)
CEILING = 4.0           # a road at least this far over a rail point is a bridge the cameras must pass under
JUNCTION_REACH = 45.0   # a road takes part in a junction when it passes this close to its centre
ROLE_ANGLE = math.radians(35)  # a lane's new road must cross at about the same angle to the approach


@dataclass
class Plan:
    schedule: object
    grid: object
    lane_map: dict
    dropped: list
    notes: list
    mover: object = None   # turns and moves points from the old junction to the new one
    rail: tuple = None     # (points, start, junction, clearances): the road the cameras follow there (camera_rail)


def _geometry(path):
    return path.get("control_centers") or [], path.get("control_distances") or []


def project(path, point):
    """(distance along ``path``, horizontal gap, unit direction) of the point of ``path`` nearest ``point``."""
    centers, distances = _geometry(path)
    best = None
    for k in range(len(centers) - 1):
        a, b = centers[k], centers[k + 1]
        dx, dz = b[0] - a[0], b[2] - a[2]
        length2 = dx * dx + dz * dz
        if length2 <= 1e-12:
            continue
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[2] - a[2]) * dz) / length2))
        gap = math.hypot(a[0] + t * dx - point[0], a[2] + t * dz - point[2])
        if best is None or gap < best[1]:
            length = math.sqrt(length2)
            best = (distances[k] + t * (distances[k + 1] - distances[k]), gap, (dx / length, dz / length))
    return best


def direction_at(path, distance):
    a = point_at_distance(path, distance - 2.0)
    b = point_at_distance(path, distance + 2.0)
    dx, dz = b[0] - a[0], b[2] - a[2]
    length = math.hypot(dx, dz) or 1.0
    return dx / length, dz / length


def _rotate(vector, angle):
    c, s = math.cos(angle), math.sin(angle)
    return vector[0] * c - vector[1] * s, vector[0] * s + vector[1] * c


class Mover:
    """Turn and move points from the old junction to the new one (seen from above)."""

    def __init__(self, old_centre, new_centre, angle):
        self.old, self.new, self.angle = old_centre, new_centre, angle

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
        if hit and hit[1] < 15.0:
            result.append((path, hit[0], hit[2]))
    return result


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


def _lead(roads, grid, old_junction):
    """How far the car drives from its start to the old junction, and the road's direction there."""
    old_hit = nearest_road(roads, grid.position, (grid.at[0], grid.at[2]))
    if old_hit is None:
        raise ValueError("The car's start is not on a known road.")
    old_path, start_distance, _ = old_hit
    old_cross = project(old_path, old_junction["centre"])
    lead = old_cross[0] - start_distance       # how far the car drives to reach the junction
    if lead <= 0:
        lead = math.dist(grid.position, old_junction["centre"])
    return lead, direction_at(old_path, old_cross[0])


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
    return not ss.out_of_reach(sections, start_section, drive + pickups) and not ss.skips(sections, start_section,
                                                                                          drive)


def entry_roads(grid, roads, old_junction, new_junction, sections=None, *, new_roads=None
                ) -> list[tuple[int, float, bool]]:
    """(path id, length before the junction, reaches) of each road the car can start on to drive into ``new_junction``.

    ``reaches`` is False when, from that road, the junction or a pickup would lie behind the
    start's streaming section or the drive would skip sections (always True without ``sections``).
    ``new_roads`` are the roads of another track that ``new_junction`` and ``sections`` belong to.
    """
    lead, old_dir = _lead(roads, grid, old_junction)
    result = []
    for option in approaches(new_roads or roads, new_junction):
        if option[1] - lead > 5.0:
            ok = not sections or _reaches(sections, grid, option, lead,
                                          _mover(option, old_dir, old_junction, new_junction))
            result.append((option[0]["id"], option[1], ok))
    return result


def _length(path):
    return (path.get("control_distances") or [0.0])[-1]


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


def camera_rail(roads, path, start, cross, junction, direction):
    """The road the intro and score cameras follow at a level's place: (points, start, junction, clearances).

    ``points`` are road centre points every RAIL_STEP units along the car's road ``path``, from
    RAIL_BEHIND units before the car's start (``start``, a distance along ``path``) to RAIL_AHEAD
    units past ``junction`` (whose distance along ``path`` is ``cross``); ``start`` and ``junction``
    in the result are their distances along the rail (horizontal). Where the car's road ends less
    than RAIL_ONWARD units past the junction, the rail turns there onto the road out of the junction
    that keeps closest to ``direction`` (the car's heading at the junction), if one turns less than
    about 120 degrees. ``clearances`` (_clearances) say where a bridge passes over the rail.
    """
    end = min(_length(path), cross + RAIL_AHEAD)
    first = max(0.0, start - RAIL_BEHIND)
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
            steps = int(min(room, RAIL_AHEAD) // RAIL_STEP)
            points += [tuple(point_at_distance(other, at + sign * RAIL_STEP * k)) for k in range(2, steps + 1)]
    along_rail = [0.0]
    for a, b in zip(points, points[1:]):
        along_rail.append(along_rail[-1] + math.hypot(b[0] - a[0], b[2] - a[2]))
    return tuple(points), along_rail[marks[0]], along_rail[marks[1]], _clearances(roads, points)


def relocate(schedule, grid, roads, old_junction, new_junction, approach=None, sections=None, *,
             new_roads=None, new_schedule=None) -> Plan:
    """Plan of the level moved from ``old_junction`` to ``new_junction`` (junctions from find_junctions).

    ``approach`` is the path id the car drives along into the new junction; by default
    the path through it with the longest road before the junction. ``sections`` (the
    track's streaming sections) give the start its new section, without which the game
    loads the old area and the car falls through an empty map; with them only roads from
    which the junction lies ahead in section order, through consecutive sections, are used
    (see the module notes).

    To move the level to another track, give that track's ``new_roads`` (``new_junction``
    and ``sections`` belong to it) and ``new_schedule``, the traffic block that will hold
    the level there (resources/track_transfer.py): the lanes go to its traffic sources,
    its first wave keeps the speeds of every lane it lists, and the level's own speeds
    are set on the roads its lanes moved to.
    """
    paths = {p["id"]: p for p in roads["paths"]}
    target_roads = new_roads or roads
    new_paths = {p["id"]: p for p in target_roads["paths"]}
    lead, old_dir = _lead(roads, grid, old_junction)
    options = approaches(target_roads, new_junction)
    if approach is not None:
        options = [o for o in options if o[0]["id"] == approach]
    options = [o for o in options if o[1] - lead > 5.0]
    if not options:
        raise ValueError("No road leads into the new junction from far enough away for the start.")
    against = []
    if sections:
        reaching = [o for o in options
                    if _reaches(sections, grid, o, lead, _mover(o, old_dir, old_junction, new_junction))]
        if not reaching:
            raise ValueError(BARRIER)
        longest = max(r[1] for r in reaching)
        against = [o for o in options if all(o is not r for r in reaching) and o[1] > longest]
        options = reaching
    path, cross, new_dir = max(options, key=lambda o: o[1])
    mover = _mover((path, cross, new_dir), old_dir, old_junction, new_junction)
    notes = [f"The car starts {lead:.0f} units before the new junction on road P{path['id']}."]
    if against:
        notes.append("Not used: " + ", ".join(f"P{o[0]['id']}" for o in against) + f" (from there {AGAINST}).")
    start_point = point_at_distance(path, cross - lead)
    heading = direction_at(path, cross - lead)
    new_grid = sg.place_start(grid, start_point, (heading[0], 0.0, heading[1]), sections)
    if sections:
        notes.append(f"The start's streaming section changes from {grid.section} to {new_grid.section}.")
    else:
        notes.append("Warning: without the track's STREAMED.DAT the start keeps its old streaming section, "
                     "so the game would not load the map at the new place.")

    def snapped(p, lift):
        target = mover.point(p)
        hit = nearest_road(target_roads, target)
        if hit is None or hit[2] > MATCH_DISTANCE:
            return target
        road = point_at_distance(hit[0], hit[1])
        return (target[0], road[1] + lift, target[2])

    pickups = tuple(replace(p, position=snapped(p.position, sg.PICKUP_HEIGHT)) for p in grid.pickups)
    ramps = []
    for ramp in grid.ramps:
        target = mover.point(ramp.position)
        facing = mover.direction((ramp.at[0], ramp.at[2]))
        hit = nearest_road(target_roads, target, facing) or nearest_road(target_roads, target)
        if hit is None:
            notes.append("A ramp had no road nearby and was left out.")
            continue
        point = point_at_distance(hit[0], hit[1])
        along = direction_at(hit[0], hit[1])
        if along[0] * facing[0] + along[1] * facing[1] < 0:
            along = (-along[0], -along[1])
        ahead = point_at_distance(hit[0], hit[1] + 3.0)
        rise = (ahead[1] - point[1]) / 3.0 if ahead else 0.0
        ramps.append(sg.place_ramp(ramp, point, (along[0], rise, along[1])))
    new_grid = replace(new_grid, pickups=pickups, ramps=tuple(ramps))

    # Every road the waves use gets the road playing the same part at the new junction: the
    # same angle to the car's approach and the same side, so a queue waiting on the right of
    # the old junction waits on the right of the new one, as far from it as before.
    lane_roads = {schedule.lane_path(lane) for wave in schedule.waves for lane in wave.lanes}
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
        found = role(candidate, new_junction["centre"], new_dir_angle)
        if found is not None:
            new_roles[candidate["id"]] = found
    lane_map, dropped, taken = {}, [], set()
    old_roles = {}
    for old_id in used_roads:
        if old_id in paths:
            found = role(paths[old_id], old_junction["centre"], old_dir_angle)
            if found is not None:
                old_roles[old_id] = found
            elif old_id in lane_roads:
                dropped.append(old_id)  # a speed alone on a far road simply stays as it is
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
        if best is None:
            if old_id in lane_roads:
                dropped.append(old_id)
        else:
            lane_map[old_id] = (best[1], best[2])
            taken.add(best[1])
    if dropped:
        notes.append(f"Roads with no match at the new junction (their lanes were left out): "
                     f"{', '.join('P%d' % p for p in dropped)}.")

    holder = new_schedule or schedule
    by_path = {}
    for source_index, source in enumerate(holder.sources):
        for slot, path_id in enumerate(source.paths):
            by_path.setdefault(path_id, (source_index, slot))
    waves, lost_vehicles, sourceless = [], 0, set()
    for number, wave in enumerate(schedule.waves):
        lanes, used = [], set()
        for lane in wave.lanes:
            mapped = lane_map.get(schedule.lane_path(lane))
            if mapped is not None and mapped[0] not in by_path:
                sourceless.add(mapped[0])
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
            lost_vehicles += len(placed) - len(kept)
            timed = list(lane.vehicles[lane.initial:])
            if not kept and not timed:
                continue
            lanes.append(replace(lane, source=source, slot=slot, initial=len(kept), vehicles=tuple(kept + timed),
                                 entry=min(max(lane.entry + offset, 0.0), length)))
        # Speeds of moved roads first (they win), then the speeds of every other road as they were.
        # On another track the other roads are that track's own: the first wave keeps the speeds
        # its traffic block lists, later waves change only the roads the level's lanes moved to.
        moved, kept = [], []
        for item in wave.speeds:
            mapped = lane_map.get(schedule.sources[item.source].paths[item.slot])
            if mapped and mapped[0] in by_path:
                moved.append(replace(item, source=by_path[mapped[0]][0], slot=by_path[mapped[0]][1]))
            elif new_schedule is None:
                kept.append(item)
        if new_schedule is not None and number == 0:
            kept = list(new_schedule.waves[0].speeds)
        speeds, seen = [], set()
        for item in moved + kept:
            if (item.source, item.slot) not in seen:
                seen.add((item.source, item.slot))
                speeds.append(item)
        waves.append(replace(wave, lanes=tuple(lanes), speeds=tuple(speeds)))
    if sourceless:
        notes.append(f"Roads with no traffic source in the event block (their lanes were left out): "
                     f"{', '.join('P%d' % p for p in sorted(sourceless))}.")
    if lost_vehicles:
        notes.append(f"{lost_vehicles} vehicles would stand past the end of their new road and were left out.")
    rail = camera_rail(target_roads, path, cross - lead, cross, new_junction, new_dir)
    return Plan(replace(holder, waves=tuple(waves)), new_grid, lane_map, dropped, notes, mover, rail)
