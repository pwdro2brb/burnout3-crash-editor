"""The smoke-test ISO planner: two buses per event, checked with the real writer."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import smoke_iso as smoke  # noqa: E402
from editor.catalog import encode_identifier  # noqa: E402
from resources import traffic_waves as tw  # noqa: E402
from resources.crash_events import CrashEvent  # noqa: E402
from resources.native_traffic import read_groups  # noqa: E402
from test_traffic_waves import EVENT, make_bgd  # noqa: E402


def event(title="Synthetic"):
    goals = (300.0, 200.0, 100.0)
    return CrashEvent("1G0001EUC3V1", "EU_C3_V1", title, 1, 0, 0, 0, EVENT, goals, goals, 8, 8)


class SmokePlanTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bgd = make_bgd()

    def count(self, schedule, model):
        return sum(1 for w in schedule.waves for l in w.lanes for v in l.vehicles if v.model == model)

    def test_two_buses_of_the_loaded_bus_model_join_the_longest_queue(self):
        plan = smoke.plan_event(self.root, event(), 1, self.bgd)
        self.assertTrue(plan.ok)
        self.assertEqual(plan.model, "HEVYCAR20")
        self.assertEqual(plan.additions, ())
        before, after = tw.read_waves(self.bgd, EVENT), plan.schedule
        self.assertEqual(self.count(after, "HEVYCAR20") - self.count(before, "HEVYCAR20"), 2)
        lane = after.waves[0].lanes[0]
        placed = [v.distance for v in lane.vehicles[:lane.initial]]
        self.assertEqual(placed[-2:], [placed[-3] - 15.0, placed[-3] - 30.0])
        self.assertIn("placed at", plan.how)
        tw.write_waves(self.bgd, EVENT, after)  # the writer accepts it
        edits = smoke.edits_for([plan], [event()])
        self.assertEqual(edits[0][3]["waves"], after)
        self.assertNotIn("model_additions", edits[0][3])
        self.assertIn("| 1 | Synthetic | HEVYCAR20 |", smoke.report([plan]))

    def without_bus(self):
        """The synthetic event with its only bus turned into a car and the bus group emptied."""
        data = bytearray(self.bgd)
        block = EVENT
        struct.pack_into("<Q", data, block + 0x2A0, encode_identifier("COMPCAR12"))
        data[block + 0x2A0 + 0x18] = 1  # kind: car
        # Physical order of the lists is 0, 1, 3, 4, 2, 5: drop list 2 and move list 5 up.
        record = bytes(data[block + 0x378:block + 0x390])
        struct.pack_into("<3I", data, block + 0x54 + 2 * 12, 0x360, 0, 0)
        struct.pack_into("<3I", data, block + 0x54 + 5 * 12, 0x360, 1, 1)
        data[block + 0x360:block + 0x378] = record
        data[block + 0x378:block + 0x390] = bytes(24)
        return bytes(data)

    def test_an_event_without_a_bus_gets_the_bus_model_when_a_slot_is_free(self):
        data = self.without_bus()
        self.assertEqual(read_groups(data, EVENT)[2], ())
        model = self.root / "PVEH" / "HEVY" / "CAR20.BTV"
        model.parent.mkdir(parents=True)
        model.write_bytes(bytes(1000))
        plan = smoke.plan_event(self.root, event(), 1, data)
        self.assertTrue(plan.ok)
        self.assertEqual((plan.model, plan.additions), ("HEVYCAR20", ("HEVYCAR20",)))
        self.assertIn("bus model HEVYCAR20 added (6 of 12 model slots)", plan.notes[0])
        orders = smoke.edits_for([plan], [event()])[0][1]
        self.assertEqual(orders[2], ("HEVYCAR20",))
        self.assertEqual(self.count(plan.schedule, "HEVYCAR20"), 2)

    def test_without_the_model_file_or_a_slot_two_heavy_vehicles_are_used(self):
        plan = smoke.plan_event(self.root, event(), 1, self.without_bus())  # no PVEH folder here
        self.assertEqual((plan.model, plan.additions), ("HEVYCAR22", ()))
        self.assertIn("no bus model, and HEVYCAR20 cannot be added (The file of HEVYCAR20 was not found", plan.notes[0])
        self.assertTrue(plan.ok)

    def test_a_full_block_turns_two_cars_into_buses(self):
        from dataclasses import replace
        schedule = tw.read_waves(self.bgd, EVENT)
        lane = schedule.waves[0].lanes[0]
        cars = (lane.vehicles[0], replace(lane.vehicles[1], model="COMPCAR12", kind=1)) + lane.vehicles[2:]
        schedule = smoke._with_lane(schedule, 0, 0, replace(lane, vehicles=cars))
        candidates = smoke._candidates(schedule, "HEVYCAR20")
        how, number, index, last = candidates[-1]
        self.assertTrue(how.startswith("the last two cars"))
        self.assertEqual(sum(len(l.vehicles) for w in last.waves for l in w.lanes),
                         sum(len(l.vehicles) for w in schedule.waves for l in w.lanes))
        self.assertEqual(self.count(last, "HEVYCAR20") - self.count(schedule, "HEVYCAR20"), 2)

    def test_identifiers_are_real_models(self):
        self.assertTrue(encode_identifier(smoke.DEFAULT_BUS))


if __name__ == "__main__":
    unittest.main()
