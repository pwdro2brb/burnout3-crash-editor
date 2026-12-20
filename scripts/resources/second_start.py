"""Where the second player's car starts (Team Crush and Double Impact) when a level's start moves.

The game reads it from transform 1 of the start grid (StartGrid.second, resources/start_grid.py). Up to
v1.3.0 the editor only turned and shifted it with the first car, so it kept the place it had beside the old
road: of 399 sampled moves, 96 put it outside the roads the game leaves open and 103 more than 6 units from
every lane.

What the 100 original levels do (USA disc; ledger .investigations/event-places):

* the second car starts 4.9 to 29.4 units from the first (half of them within 6.3), beside it (at most 6
  units behind and 3.6 ahead), at its height and facing its way (within 6 degrees);
* 95 of them stand on a traffic lane: 51 on one that runs their way, 44 on one that runs the other way;
* all of them stand in the open area of the track (resources/track_walls.py), where the race route runs
  their way; 97 have 45 units of straight road ahead (the other three 34 to 36), and in 97 no wall of the
  game stands between the two cars;
* no vehicle stands within 18 units of them, or less than 27 ahead on their line, when the level starts,
  and the first one that drives through their place comes after 11 seconds (at the lanes' speeds, in 32
  levels).

``find`` looks for such a place: a lane beside the car, the nearest that keeps those rules; with none, the
road beside the car; and then the car's own lane, a little ahead of it. When no place keeps every rule it
gives the one that breaks the least, with what is wrong there (Place.problems), so the editor can say it.
Asked about the 100 originals without knowing their second car, it finds a place that keeps every rule in
all of them, within 3 units of the game's own in 75.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from resources import start_grid as sg
from resources.native_roads import direction_at, point_at_distance, project
from resources.traffic_waves import lane_speed

NEAREST, FARTHEST = 4.9, 30.0   # units from the first car
BEHIND, AHEAD = 6.0, 4.0        # how far behind or ahead of it the second car can stand
PARALLEL = 0.94                 # a lane beside the car runs within about 20 degrees of its way, or of the opposite
SAME_HEIGHT = 1.0               # and passes at its height: another level of the road is not beside it
NEAR_START = 12.0               # no vehicle of a wave that starts with the event stands this close to a car's start
ROOM_AHEAD = 27.0               # or this little ahead of it, on its line (the first car of the originals has 40)
QUIET = 10.0                    # seconds after the start before which no vehicle may drive through the place
LANE_REACH = 3.5                # a vehicle on a lane whose centre passes this close to a car hits it
GOOD_RUN, SHORT_RUN = 45.0, 30.0  # straight road ahead before a wall: what 97 of the 100 have; less than any has
UNITS_PER_SPEED = 1.609344 / 3.6  # a lane speed of 1 (about a mile per hour) in units per second
# What a place costs, in units of distance from the first car. The rules it breaks cost more than any distance.
OTHER_WAY, OTHER_SIDE, CLOSED_OFF, SHORTER_RUN = 4.0, 2.0, 15.0, 5.0
NO_LANE, SAME_LANE = 25.0, 45.0
OUTSIDE = "outside the roads the game leaves open"
STANDING = "against a vehicle that stands there or right ahead"
ROUTE = "where the race route runs the other way (the red barrier would be in front of it)"
TRAFFIC = "in the way of the traffic, which is there {:.0f} seconds after the start"
WALL = "with one of the game's walls {:.0f} units ahead"
FAR = "{:.0f} units from the first car (5 to 29 in the game's own levels)"
BREAKS = {OUTSIDE: 1600.0, STANDING: 800.0, ROUTE: 400.0, TRAFFIC: 200.0, WALL: 100.0}


@dataclass(frozen=True)
class Place:
    """A start for the second car: ``road`` is the lane it stands on (None beside the car, on no lane), ``way``
    1 when that lane runs the car's way and -1 when it runs the other way, ``gap`` the distance between the two
    cars, ``problems`` the rules of the original levels it breaks."""
    car: sg.Car
    road: int | None
    way: int
    gap: float
    ahead: bool = False
    problems: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        """Where the second car starts, for the note of a move."""
        where = (f"{self.gap:.0f} units ahead of the first, on the same road" if self.ahead else
                 f"{self.gap:.0f} units beside the first" + (
                     "" if self.road is None else f", on road P{self.road}" + (
                         "" if self.way > 0 else ", which runs the other way")))
        text = f"In Team Crush and Double Impact the second car starts {where}."
        if self.problems:
            text += (f" Warning: no good place for it was found there: it would start {' and '.join(self.problems)}. "
                     "Choose another place, or place it yourself (Second player's car, in the list).")
        return text


def meets(schedule, paths, at) -> float | None:
    """Seconds after the start at which the first vehicle of the level's traffic drives through ``at``
    (0 when it stands there), or None. ``paths``: the roads by id."""
    first = None
    for number, wave in enumerate(schedule.waves):
        for lane in wave.lanes:
            path = paths.get(schedule.lane_path(lane))
            hit = project(path, at) if path is not None else None
            if (hit is None or hit[1] > LANE_REACH
                    or abs(point_at_distance(path, hit[0])[1] - at[1]) > 4.0):   # (a bridge over it)
                continue
            speed = (lane_speed(schedule, number, lane.source, lane.slot)[0] or 0.0) * UNITS_PER_SPEED
            for index, vehicle in enumerate(lane.vehicles):
                stands = index < lane.initial
                to_go = hit[0] - (vehicle.distance if stands else lane.entry)
                seconds = max(0.0, wave.start) + (0.0 if stands else vehicle.time)
                if to_go > LANE_REACH and speed > 0.0:
                    seconds += to_go / speed
                elif abs(to_go) > LANE_REACH:   # already past it, or it never moves
                    continue
                first = seconds if first is None else min(first, seconds)
    return first


def in_the_way(point, start, way) -> bool:
    """Whether a vehicle standing at ``point`` leaves a car no room to start at ``start`` along ``way`` ((dx, dz)):
    within NEAR_START of it, or less than ROOM_AHEAD ahead on its line."""
    if math.dist(point, start) < NEAR_START:
        return True
    dx, dz = point[0] - start[0], point[2] - start[2]
    return (0.0 < dx * way[0] + dz * way[1] < ROOM_AHEAD and abs(dz * way[0] - dx * way[1]) < LANE_REACH
            and abs(point[1] - start[1]) < 4.0)   # (a bridge over it)


def _standing(schedule, paths, at, way) -> bool:
    """Whether a vehicle of a wave that starts with the event stands in the way of a car that starts at ``at``."""
    for wave in schedule.waves:
        if wave.start > 0.0:
            continue
        for lane in wave.lanes:
            path = paths.get(schedule.lane_path(lane))
            if path is not None and any(in_the_way(point_at_distance(path, v.distance), at, way)
                                        for v in lane.vehicles[:lane.initial]):
                return True
    return False


def _spots(grid, roads, heading):
    """(cost, point, way, road, lane's way, ahead) of every place to try around the first car."""
    start = grid.position
    own = None
    for path in roads["paths"]:
        hit = project(path, start)
        if hit is None:
            continue
        cos = hit[2][0] * heading[0] + hit[2][1] * heading[1]
        if hit[1] < NEAREST:
            if cos >= PARALLEL and (own is None or hit[1] < own[0]):
                own = (hit[1], path, hit[0])
            continue
        point = point_at_distance(path, hit[0])
        ahead = (point[0] - start[0]) * heading[0] + (point[2] - start[2]) * heading[1]
        if (hit[1] > FARTHEST or abs(cos) < PARALLEL or abs(point[1] - start[1]) > SAME_HEIGHT
                or not -BEHIND <= ahead <= AHEAD):
            continue
        sign = 1 if cos > 0 else -1
        yield (hit[1] + (0.0 if sign > 0 else OTHER_WAY), point, (hit[2][0] * sign, hit[2][1] * sign), path["id"],
               sign, False)
    for side in (1, -1):
        for offset in (5.0, 5.5, 6.0, 7.0, 8.0):
            yield (NO_LANE + offset, (start[0] - heading[1] * offset * side, start[1],
                                      start[2] + heading[0] * offset * side), heading, None, 1, False)
    for offset in (8.0, 10.0, 12.0):
        if own is not None:
            point, way = point_at_distance(own[1], own[2] + offset), direction_at(own[1], own[2] + offset)
            yield SAME_LANE + offset, point, way, own[1]["id"], 1, True


def _broken(point, way, paths, schedule, walls) -> list:
    """(rule, number for its text or None) of each rule of the original levels that a car breaks at ``point``
    heading along ``way`` ((dx, dz)); those of ``schedule`` and ``walls`` only when they are given."""
    broken = []
    if walls is not None:   # ASSUMPTION A-0003: the walls stand on the edges of the open area
        if not walls.open_across(point, way):
            broken.append((OUTSIDE, None))
        elif (run := walls.straight_run(point, way, GOOD_RUN)) < SHORT_RUN:
            broken.append((WALL, run))
        if any(r is not None and r[0] * way[0] + r[1] * way[1] <= 0.0 for r in walls.route_ways(point)):
            broken.append((ROUTE, None))
    if schedule is not None:
        if _standing(schedule, paths, point, way):
            broken.append((STANDING, None))
        elif (seconds := meets(schedule, paths, point)) is not None and seconds < QUIET:
            broken.append((TRAFFIC, seconds))
    return broken


def _said(broken) -> tuple[str, ...]:
    return tuple(rule if number is None else rule.format(number) for rule, number in broken)


def check(grid, roads, schedule=None, walls=None) -> tuple[str, ...]:
    """What is wrong with the place of the second car of ``grid``, as texts (empty when nothing is)."""
    car = grid.second
    if car is None or not (roads or {}).get("paths"):
        return ()
    broken = _broken(car.position, (car.at[0], car.at[2]), {p["id"]: p for p in roads["paths"]}, schedule, walls)
    gap = math.dist(car.position, grid.position)
    return _said(broken + ([(FAR, gap)] if gap > FARTHEST + NEAREST else []))


def find(grid, roads, schedule=None, walls=None) -> Place | None:
    """The second car's start beside the first one of ``grid`` (a StartGrid whose start stands on a road of
    ``roads``); None without roads. ``schedule`` is the level's traffic there and ``walls``
    (track_walls.read_walls) the track's: without them its rules are not checked."""
    if not (roads or {}).get("paths"):
        return None
    length = math.hypot(grid.at[0], grid.at[2]) or 1.0
    heading = (grid.at[0] / length, grid.at[2] / length)
    paths = {p["id"]: p for p in roads["paths"]}

    def side(point):
        return (point[2] - grid.position[2]) * heading[0] - (point[0] - grid.position[0]) * heading[1]

    was = side(grid.second.position) if grid.second is not None else 0.0
    best = None
    for cost, point, way, road, lane_way, ahead in _spots(grid, roads, heading):
        broken = _broken(point, way, paths, schedule, walls)
        cost += sum(BREAKS[rule] for rule, _number in broken) + (OTHER_SIDE if was * side(point) < 0.0 else 0.0)
        if walls is not None:
            between = [tuple(a + (b - a) * k / 10 for a, b in zip(grid.position, point)) for k in range(1, 10)]
            cost += ((SHORTER_RUN if walls.straight_run(point, way, GOOD_RUN) < GOOD_RUN else 0.0)
                     + (0.0 if all(walls.open_at(p) for p in between) else CLOSED_OFF))
        if best is None or cost < best[0] - 1e-9:
            best = (cost, point, way, road, lane_way, ahead, broken)
    _cost, point, way, road, lane_way, ahead, broken = best
    position = tuple(float(v) for v in point)
    return Place(sg.Car(*sg.frame((way[0], 0.0, way[1]), level=True), position), road, lane_way,
                 math.dist(position, grid.position), ahead, _said(broken))
