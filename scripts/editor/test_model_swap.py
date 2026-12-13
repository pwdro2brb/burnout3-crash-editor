"""Replacing an event's traffic models with models of the same group from other events."""
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier
from resources import model_swap as ms
from resources import traffic_waves as tw
from resources.native_edit import prepare_changes
from resources.native_traffic import read_groups
from test_traffic_waves import EVENT, GROUPS, WaveExportTests, make_bgd


class ModelSwapTests(unittest.TestCase):
    def setUp(self):
        self.bgd = make_bgd()

    def test_replacement_rewrites_group_and_wave_records_only(self):
        swaps = {"COMPCAR12": "COMPCAR18", "HEVYCAR27": "HEVYCAR24"}
        edited = ms.replace_models(self.bgd, EVENT, swaps)
        self.assertEqual(len(edited), len(self.bgd))
        groups = read_groups(edited, EVENT)
        self.assertEqual(groups[0], ("COMPCAR14", "COMPCAR18"))
        self.assertEqual(groups[5], ("HEVYCAR24",))
        waves = tw.read_waves(edited, EVENT)
        names = [(v.model, v.trailer) for w in waves.waves for l in w.lanes for v in l.vehicles]
        self.assertIn(("COMPCAR18", None), names)
        self.assertIn(("HEVYCAR22", "HEVYCAR24"), names)
        self.assertNotIn("COMPCAR12", {n for pair in names for n in pair})
        changed = [i for i in range(len(edited)) if edited[i] != self.bgd[i]]
        self.assertTrue(all(EVENT <= i < EVENT + 0x1000 for i in changed))
        # Swapping back restores the original file byte for byte.
        back = ms.replace_models(edited, EVENT, {v: k for k, v in swaps.items()})
        self.assertEqual(back, self.bgd)

    def test_rejects_other_groups_duplicates_unknown_and_unloaded_models(self):
        for swaps, message in (({"COMPCAR12": "HEVYCAR19"}, "same group"),
                               ({"COMPCAR12": "COMPCAR14"}, "only once"),
                               ({"COMPCAR12": "HEVYCAR28"}, "same group"),
                               ({"COMPCAR11": "COMPCAR18"}, "not loaded"),
                               ({"COMPCAR12": "COMPCAR18", "COMPCAR14": "COMPCAR18"}, "only once")):
            with self.subTest(swaps=swaps):
                with self.assertRaisesRegex(ValueError, message):
                    ms.replace_models(self.bgd, EVENT, swaps)

    def test_candidates_exclude_models_already_loaded(self):
        groups = read_groups(self.bgd, EVENT)
        options = ms.candidates_for(groups, "COMPCAR12")
        self.assertNotIn("COMPCAR14", options)
        self.assertIn("COMPCAR18", options)
        self.assertEqual(ms.candidates_for(groups, "HEVYCAR22"), ("HEVYCAR23",))
        with self.assertRaises(ValueError):
            ms.candidates_for(groups, "COMPCAR11")

    def test_rename_schedule_matches_the_written_file(self):
        swaps = {"HEVYCAR33": "HEVYCAR31"}
        schedule = tw.read_waves(self.bgd, EVENT)
        renamed = ms.rename_schedule(schedule, swaps)
        written = tw.read_waves(ms.replace_models(self.bgd, EVENT, swaps), EVENT)
        self.assertEqual(renamed.waves, written.waves)
        self.assertEqual(renamed.models, written.models)

    def test_record_offsets_cover_every_wave_vehicle(self):
        offsets = tw.vehicle_record_offsets(self.bgd, EVENT)
        self.assertEqual(len(offsets), 6)
        first = struct.unpack_from("<Q", self.bgd, offsets[0])[0]
        self.assertEqual(first, encode_identifier("COMPCAR14"))


class ModelAdditionTests(unittest.TestCase):
    def setUp(self):
        self.bgd = make_bgd()

    def test_added_models_move_the_groups_to_the_free_tail_only(self):
        edited = ms.add_models(self.bgd, EVENT, ["COMPCAR18", "HEVYCAR21"])
        groups = read_groups(edited, EVENT)
        self.assertEqual(groups[0], ("COMPCAR14", "COMPCAR12", "COMPCAR18"))
        self.assertEqual(groups[2], ("HEVYCAR20", "HEVYCAR21"))
        self.assertEqual(groups[1], GROUPS[1])
        self.assertEqual(tw.read_waves(edited, EVENT).waves, tw.read_waves(self.bgd, EVENT).waves)
        changed = [i - EVENT for i in range(len(edited)) if edited[i] != self.bgd[i]]
        # Only the group headers (0x54..0x9C) and the new arrays in the old zero tail change.
        old_end = max(s + 24 * c for s, c, _cap in (struct.unpack_from("<3I", self.bgd, EVENT + 0x54 + 12 * g)
                                                     for g in range(6)))
        self.assertTrue(all(0x54 <= i < 0x9C or i >= old_end for i in changed))
        self.assertTrue(all(b == 0 for b in self.bgd[EVENT + old_end:EVENT + 0x1000]))

    def test_additions_respect_groups_limits_and_duplicates(self):
        groups = read_groups(self.bgd, EVENT)
        self.assertIsNone(ms.can_add(groups, "COMPCAR18"))
        self.assertIn("already loaded", ms.can_add(groups, "COMPCAR14"))
        self.assertIn("not a traffic model", ms.can_add(groups, "HEVYCAR28"))
        full = (tuple(ms.CANDIDATES[0][:6]),) + groups[1:]  # 6 cars + 4 others = 10, plus 2 trams
        self.assertIn("All 12 model slots", ms.can_add(full, "COMPCAR19", extra=("TSPCCAR1", "TSPCCAR2")))
        self.assertIsNone(ms.can_add(full, "COMPCAR19", extra=("TSPCCAR1",)))
        with self.assertRaises(ValueError):
            ms.add_models(self.bgd, EVENT, ["COMPCAR14"])
        self.assertEqual(ms.group_of("HEVYCAR29"), 5)

    def test_each_model_file_must_fit_a_slot(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sizes = {"COMPCAR14": 100_000, "COMPCAR12": 200_000, "HEVYCAR33": 1, "HEVYCAR20": 1,
                     "HEVYCAR22": 1, "HEVYCAR27": 1, "COMPCAR18": ms.MODEL_SLOT_BYTES, "COMPCAR17": 400_000}
            for name, size in sizes.items():
                target = ms.model_file(root, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(bytes(size))
            groups = read_groups(self.bgd, EVENT)
            self.assertEqual(ms.budget(groups, root=root)["largest"], 200_000)
            self.assertIsNone(ms.can_add(groups, "COMPCAR18", root=root))  # exactly one slot
            self.assertIn("larger than a model slot", ms.can_add(groups, "COMPCAR17", root=root))
            self.assertIn("not found", ms.can_add(groups, "COMPCAR19", root=root))

    def with_header_model(self, flag, offset, model="TSPCCAR3"):
        data = bytearray(self.bgd)
        data[EVENT + 0xB5] |= flag
        struct.pack_into("<Q", data, EVENT + offset, encode_identifier(model))
        return bytes(data)

    def test_header_models_follow_the_flag_bits(self):
        self.assertEqual(ms.header_models(self.bgd, EVENT), ())
        for flag, offset in ms.HEADER_MODELS:
            with self.subTest(flag=flag):
                self.assertEqual(ms.header_models(self.with_header_model(flag, offset), EVENT), ("TSPCCAR3",))
        # An ID without its flag bit is not loaded.
        data = bytearray(self.bgd)
        struct.pack_into("<Q", data, EVENT + 0x10, encode_identifier("TSPCCAR3"))
        self.assertEqual(ms.header_models(bytes(data), EVENT), ())

    def test_a_header_model_takes_a_slot_when_adding(self):
        # Cool for Crash: 11 models in the lists + the tram of the header = 12 slots in use.
        names = ["COMPCAR11", "COMPCAR13", "COMPCAR15", "COMPCAR16", "COMPCAR17", "COMPCAR19",
                 "HEVYCAR11", "HEVYCAR12", "HEVYCAR13"]
        base = ms.add_models(self.bgd, EVENT, names[:3])
        self.assertEqual(sum(len(g) for g in read_groups(base, EVENT)), 9)
        with_tram = self.with_header_model(0x04, 0x10)
        with_tram = ms.add_models(with_tram, EVENT, names[:5])  # 6 + 5 = 11 lists + 1 header model
        self.assertEqual(ms.extra_models(with_tram, EVENT), ("TSPCCAR3",))
        with self.assertRaisesRegex(ValueError, "All 12 model slots"):
            ms.add_models(with_tram, EVENT, ["HEVYCAR19"])
        # Without the header model the same lists still have a free slot.
        plain = ms.add_models(self.bgd, EVENT, names[:5])
        self.assertEqual(sum(len(g) for g in read_groups(ms.add_models(plain, EVENT, ["HEVYCAR19"]), EVENT)), 12)


    def test_adding_the_tram_writes_only_its_header_slot(self):
        edited = ms.add_models(self.bgd, EVENT, [ms.TRAM_MODEL])
        changed = {i - EVENT for i in range(len(edited)) if edited[i] != self.bgd[i]}
        self.assertTrue(changed <= set(range(0x10, 0x18)) | {0xB5, 0xB6})
        self.assertEqual(ms.header_models(edited, EVENT), (ms.TRAM_MODEL,))
        self.assertEqual((edited[EVENT + 0xB5], edited[EVENT + 0xB6]), (0x04, 1))
        self.assertEqual(read_groups(edited, EVENT), read_groups(self.bgd, EVENT))
        schedule = tw.read_waves(edited, EVENT)
        self.assertEqual(schedule.waves, tw.read_waves(self.bgd, EVENT).waves)
        self.assertEqual(schedule.models[ms.TRAM_MODEL], tw.TRAM_GROUP)
        self.assertEqual(ms.extra_models(edited, EVENT), (ms.TRAM_MODEL,))
        # A group model in the same call joins its group.
        both = ms.add_models(self.bgd, EVENT, ["COMPCAR18", ms.TRAM_MODEL])
        self.assertEqual(read_groups(both, EVENT)[0], ("COMPCAR14", "COMPCAR12", "COMPCAR18"))
        self.assertEqual(ms.header_models(both, EVENT), (ms.TRAM_MODEL,))
        # A train the header already loads stays, and the count covers both.
        train = bytearray(self.with_header_model(0x02, 0x08, "TSPCCAR1"))
        train[EVENT + 0xB6] = 1
        with_both = ms.add_models(bytes(train), EVENT, [ms.TRAM_MODEL])
        self.assertEqual(ms.header_models(with_both, EVENT), ("TSPCCAR1", ms.TRAM_MODEL))
        self.assertEqual(with_both[EVENT + 0xB6], 2)

    def test_the_tram_is_refused_when_it_cannot_load(self):
        groups = read_groups(self.bgd, EVENT)
        self.assertIsNone(ms.can_add(groups, ms.TRAM_MODEL))
        self.assertIn("already loaded", ms.can_add(groups, ms.TRAM_MODEL, extra=(ms.TRAM_MODEL,)))
        self.assertIn("not a traffic model", ms.can_add(groups, "TSPCCAR1"))   # the trains are not offered
        loaded = ms.add_models(self.bgd, EVENT, [ms.TRAM_MODEL])
        with self.assertRaisesRegex(ValueError, "already loaded"):
            ms.add_models(loaded, EVENT, [ms.TRAM_MODEL])
        full = ms.add_models(self.bgd, EVENT, ["COMPCAR11", "COMPCAR13", "COMPCAR15", "COMPCAR16",
                                               "COMPCAR17", "COMPCAR19"])
        with self.assertRaisesRegex(ValueError, "All 12 model slots"):
            ms.add_models(full, EVENT, [ms.TRAM_MODEL])
        with self.assertRaisesRegex(ValueError, "holds another model"):
            ms.add_models(self.with_header_model(0x04, 0x10, "TSPCCAR4"), EVENT, [ms.TRAM_MODEL])
        with self.assertRaisesRegex(ValueError, "counts a different number"):
            ms.add_models(self.with_header_model(0x01, 0x00, "TSPCCAR1"), EVENT, [ms.TRAM_MODEL])


class ModelSwapExportTests(WaveExportTests):
    def test_prepare_changes_adds_the_tram_and_the_waves_that_use_it(self):
        lane = self.schedule.waves[0].lanes[0]
        tram = replace(lane.vehicles[1], model=tw.TRAM_MODEL, kind=tw.TRAM_TYPE)
        first = replace(self.schedule.waves[0], lanes=(replace(
            lane, vehicles=(lane.vehicles[0], tram) + lane.vehicles[2:]),) + self.schedule.waves[0].lanes[1:])
        waves = replace(self.schedule, waves=(first,) + self.schedule.waves[1:],
                        models={**self.schedule.models, tw.TRAM_MODEL: tw.TRAM_GROUP})
        plan = prepare_changes(self.root, self.event, GROUPS, model_additions=[tw.TRAM_MODEL], waves=waves,
                               expected_waves=self.schedule.waves)
        (_rel, (_old, new)), = plan.items()
        self.assertEqual(ms.header_models(new, EVENT), (tw.TRAM_MODEL,))
        self.assertEqual(read_groups(new, EVENT), GROUPS)
        self.assertEqual(tw.read_waves(new, EVENT).waves, waves.waves)
        # Without the tram in the export the same waves are refused.
        with self.assertRaisesRegex(ValueError, "loaded models|as a tram"):
            prepare_changes(self.root, self.event, GROUPS, waves=waves, expected_waves=self.schedule.waves)

    def test_prepare_changes_applies_swaps_then_order_and_waves(self):
        swaps = {"COMPCAR12": "COMPCAR18"}
        orders = (("COMPCAR18", "COMPCAR14"), *GROUPS[1:])
        waves = ms.rename_schedule(self.edited(), swaps)
        plan = prepare_changes(self.root, self.event, orders, expected_orders=GROUPS, model_swaps=swaps,
                               waves=waves, expected_waves=self.schedule.waves)
        (_rel, (_old, new)), = plan.items()
        self.assertEqual(read_groups(new, EVENT), orders)
        self.assertEqual(tw.read_waves(new, EVENT).waves[1].start, 3.5)

    def test_prepare_changes_adds_a_model_used_by_the_waves(self):
        added = ms.add_models(self.track.read_bytes(), EVENT, ["COMPCAR18"])
        schedule = tw.read_waves(added, EVENT)
        lane = schedule.waves[0].lanes[0]
        from dataclasses import replace
        lane = replace(lane, vehicles=(replace(lane.vehicles[0], model="COMPCAR18"),) + lane.vehicles[1:])
        waves = replace(schedule, waves=(replace(schedule.waves[0], lanes=(lane,) + schedule.waves[0].lanes[1:]),)
                        + schedule.waves[1:])
        orders = (("COMPCAR14", "COMPCAR12", "COMPCAR18"), *GROUPS[1:])
        plan = prepare_changes(self.root, self.event, orders, expected_orders=GROUPS, model_additions=["COMPCAR18"],
                               waves=waves, expected_waves=self.schedule.waves)
        (_rel, (_old, new)), = plan.items()
        self.assertEqual(read_groups(new, EVENT), orders)
        self.assertEqual(tw.read_waves(new, EVENT).waves[0].lanes[0].vehicles[0].model, "COMPCAR18")

    def test_prepare_changes_with_only_a_swap_is_a_change(self):
        plan = prepare_changes(self.root, self.event,
                               (("COMPCAR14", "COMPCAR18"), *GROUPS[1:]), model_swaps={"COMPCAR12": "COMPCAR18"})
        self.assertEqual(len(plan), 1)


if __name__ == "__main__":
    unittest.main()
