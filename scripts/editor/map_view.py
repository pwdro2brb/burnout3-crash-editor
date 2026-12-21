"""Which way the world's X axis goes on the editor's maps.

The game's world is right-handed, with Y up. Seen from above with Z up the screen, as on every map of the
editor, X therefore grows to the LEFT. Up to version 1.4.0 the maps drew it to the right, so they were mirror
images of the game: a road that turns right there turned left on the map. The game's own data tells the side:
with X to the left, the oncoming lanes lie on the driver's left on the tracks of the USA and Europe (296 of the
314 pairs of lanes side by side) and on the driver's right on those of Asia, where one drives on the left
(52 of 52).

Whatever turns a position of the world into a place on a map, or a place on a map into a position, uses
``across``: the direction is written here only.
"""
from __future__ import annotations


def across(distance: float) -> float:
    """A distance along the world's X as the map shows it, positive to the right of the screen, and the
    other way round: it is its own inverse."""
    return -distance
