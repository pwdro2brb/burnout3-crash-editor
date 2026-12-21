"""Which way X goes on the editor's maps: a road that turns right in the game turns right on them."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from editor import gui, native_events_ui as ui
from editor.map_view import across


def on_the_right(project, forward=(0.0, 0.0, 1.0), at=(0.0, 0.0, 0.0), reach=10.0):
    """Whether a map shows a driver's right-hand side on the right of the way they drive.

    The world is right-handed with Y up, so the driver's right is forward x up = (-fz, 0, fx).
    """
    aside = (-forward[2], 0.0, forward[0])
    (x, y), (fx, fy), (rx, ry) = (project([a + reach * d for a, d in zip(at, way)])
                                  for way in ((0.0, 0.0, 0.0), forward, aside))
    return (fx - x) * (ry - y) - (fy - y) * (rx - x) > 0       # (a canvas grows downwards)


class MapViewTests(unittest.TestCase):
    def test_x_grows_to_the_left_and_the_way_back_is_the_same(self):
        self.assertEqual(across(3.5), -3.5)
        self.assertEqual(across(across(-7.25)), -7.25)

    def test_the_check_itself_tells_a_mirrored_map(self):
        self.assertFalse(on_the_right(lambda p: (p[0], -p[2])))       # the maps up to version 1.4.0
        self.assertTrue(on_the_right(lambda p: (-p[0], -p[2])))

    def test_the_track_paths_show_a_right_turn_as_one(self):
        project = ui._frame([{"center": [[0, 0, 0], [100, 0, 50]]}], 300, 200)
        for forward in ((0, 0, 1), (1, 0, 0), (0.6, 0, -0.8)):
            self.assertTrue(on_the_right(project, forward, at=(20.0, 0.0, 10.0)))

    def test_the_live_map_reads_a_click_the_same_way(self):
        view, width, height = (100, 200, 100), 500, 400
        centre = gui.map_to_world(view, width, height, 250, 200)
        up, right = gui.map_to_world(view, width, height, 250, 150), gui.map_to_world(view, width, height, 300, 200)
        self.assertEqual(centre, (100, 200))
        self.assertGreater(up[1], centre[1])                          # up the screen: more Z
        self.assertLess(right[0], centre[0])                          # to the right: less X


if __name__ == "__main__":
    unittest.main()
