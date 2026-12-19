"""Streaming sections of a track (STREAMED.DAT) and the section a start position belongs to.

The level loader keeps a pointer to the car's start transform, and the streamer
(FUN_00150be0 -> the window built by FUN_00302d20) takes the section number stored
at +0x40 of that transform: it loads the sections around that number, in a loop.
A start moved into another section without changing that number makes the game
load the old area, so the car falls through an empty map.

STREAMED.DAT is a chain of records: a 16-byte header (1, section number, record
size, 0), then four corners (x, y, z, w) of the section's area; the next record
starts ``size`` bytes later. Every section has two records. A start lies inside
the quadrilateral of its section (seen from above); where two sections overlap
the lower number is the one the originals use.

FUN_00302d20 loads two windows around that number: 9 sections from 4 before it and 17
from 8 before it, counting past the last section into the first ones. FUN_00302160 moves
both on by one section whenever the car is in a section ahead of the middle one, and never
back. On a track that does not loop (the point-to-point race tracks), counting past the last
section loads the far start of the track; no original Crash event starts on such a track,
and a level moved two sections from the end of one lost the ground's collision after a short
drive (the user's play test of the mega test ISO), so moved levels keep END_MARGIN sections
from the end there (ASSUMPTION A-0004).
"""
from __future__ import annotations

import math
from pathlib import Path
import struct

END_MARGIN = 8         # ASSUMPTION A-0004: the second window reaches 8 sections past the car's

SECTION_FIELD = 0x40   # in each 0x50-byte start transform of resource 0


def read_sections(data: bytes) -> dict[int, list[tuple[tuple[float, float], ...]]]:
    """Section number -> list of areas (four (x, z) corners each) from STREAMED.DAT bytes."""
    sections: dict[int, list] = {}
    offset = 0
    while offset + 0x50 <= len(data):
        kind, number, size, _pad = struct.unpack_from("<4I", data, offset)
        if kind != 1 or not size or size % 0x800 or offset + size > len(data):
            break
        corners = tuple((x, z) for x, _y, z, _w in
                        (struct.unpack_from("<4f", data, offset + 0x10 + 0x10 * k) for k in range(4)))
        sections.setdefault(number, []).append(corners)
        offset += size
    if not sections:
        raise ValueError("STREAMED.DAT has no section records in the researched layout.")
    return sections


def streamed_path(root, track: str) -> Path:
    region, _, rest = track.partition("_")
    return Path(root) / "TRACKS" / region / rest / "STREAMED.DAT"


def _inside(point, corners) -> bool:
    sign = None
    for i in range(len(corners)):
        (x1, z1), (x2, z2) = corners[i], corners[(i + 1) % len(corners)]
        cross = (x2 - x1) * (point[1] - z1) - (z2 - z1) * (point[0] - x1)
        if abs(cross) < 1e-9:
            continue
        if sign is None:
            sign = cross > 0
        elif (cross > 0) != sign:
            return False
    return True


def containing(sections, position) -> list[int]:
    """Every section whose area holds ``position`` (x, y, z), lowest first."""
    point = (position[0], position[2])
    return sorted(number for number, areas in sections.items() if any(_inside(point, area) for area in areas))


def section_of(sections, position) -> int | None:
    """The section whose area holds ``position`` (x, y, z); the lowest number when several do."""
    found = containing(sections, position)
    return found[0] if found else None


def offset(sections, base: int, number: int) -> int:
    """How many sections ``number`` lies after ``base`` on the track's loop (negative: before it)."""
    count = max(sections) + 1
    return (number - base + count // 2) % count - count // 2


def out_of_reach(sections, start_section: int, points) -> list[int]:
    """Indices of ``points`` that only sections before the start's hold (points outside every section do not count).

    In every original Crash event the car drives towards higher section numbers: the
    drive to its junction and its pickups lie in the start's section or after it.
    Behind the car the game blocks the way back with a red barrier, so a level whose
    junction lies only in lower sections meets that barrier in front of the car.
    """
    result = []
    for index, point in enumerate(points):
        found = containing(sections, point)
        if found and all(offset(sections, start_section, number) < 0 for number in found):
            result.append(index)
    return result


def skips(sections, start_section: int, drive) -> list[int]:
    """Indices of ``drive`` points (in driving order) where the road enters a section that is not next to the last one.

    Every original drive from a start to its junction goes through consecutive sections
    (a road that leaves section 38 straight into section 46 was never used by the game).
    """
    result, current = [], 0
    for index, point in enumerate(drive):
        found = [offset(sections, start_section, number) for number in containing(sections, point)]
        if not found:
            continue
        near = [o for o in found if abs(o - current) <= 1]
        if near:
            current = max(near)
        else:
            result.append(index)
            current = min(found, key=lambda o: abs(o - current))
    return result


def _centre(areas):
    area = areas[0]
    return sum(c[0] for c in area) / len(area), sum(c[1] for c in area) / len(area)


def loops(sections) -> bool:
    """Whether the last section joins the first, as on every track with Crash levels; on a
    point-to-point race track the last section lies thousands of units from the first."""
    numbers = sorted(sections)
    gaps = sorted(math.dist(_centre(sections[a]), _centre(sections[b])) for a, b in zip(numbers, numbers[1:])
                  if b == a + 1)
    if not gaps:
        return True
    return math.dist(_centre(sections[numbers[-1]]), _centre(sections[numbers[0]])) <= 3.0 * gaps[len(gaps) // 2]


def near_end(sections, points, margin=END_MARGIN) -> list[int]:
    """Indices of ``points`` that, on a track that does not loop, only sections within ``margin`` of
    the last hold: there the streamer would load the far start of the track as the next sections
    (ASSUMPTION A-0004). Points outside every section do not count."""
    if loops(sections):
        return []
    last = max(sections)
    result = []
    for index, point in enumerate(points):
        found = containing(sections, point)
        if found and all(number > last - margin for number in found):
            result.append(index)
    return result


def nearest_section(sections, position) -> int:
    """section_of, or the section whose area centre is nearest when no area holds the point."""
    found = section_of(sections, position)
    if found is not None:
        return found
    point = (position[0], position[2])

    def gap(item):
        number, areas = item
        return min(((sum(c[0] for c in area) / 4 - point[0]) ** 2 + (sum(c[1] for c in area) / 4 - point[1]) ** 2)
                   for area in areas)

    return min(sections.items(), key=gap)[0]
