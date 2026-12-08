"""Run with python -m unittest discover -s tests (no HA installation needed)."""

import sys
import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/gwf_meter")
)
from model import HOUR, Archive, UnusualReading


class ReadingReminderTest(unittest.TestCase):
    def test_fixed_days_and_local_morning(self):
        from model import reading_reminder_dates, reading_reminder_day

        zone = ZoneInfo("Europe/Zurich")
        for hour, minute, expected in [(8, 59, date(2027, 3, 27)), (9, 0, date(2027, 3, 28))]:
            self.assertEqual(reading_reminder_day(datetime(2027, 3, 28, hour, minute, tzinfo=zone)), expected)
        anchor = date(2026, 12, 6)
        self.assertEqual(reading_reminder_dates(anchor, date(2027, 3, 5), 90), (None, date(2027, 3, 6)))
        self.assertEqual(reading_reminder_dates(anchor, date(2027, 3, 6), 90), (date(2027, 3, 6), date(2027, 6, 4)))
        self.assertEqual(reading_reminder_dates(anchor, date(2027, 6, 7), 90), (date(2027, 6, 4), date(2027, 9, 2)))
        self.assertEqual(reading_reminder_dates(date(2028, 2, 28), date(2028, 2, 29), 1),
                         (date(2028, 2, 29), date(2028, 3, 1)))


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Archive(Path(folder.name) / "water.sqlite3")
        self.store.init()

    def frame(self, t, count, boot="0000000a", base=0):
        self.store.ingest(t, f"{boot}:{base}:{count}")

    def anchor(self, t, v, replace=False):
        self.store.record(t, v, 10 * HOUR, replace)

    def test_calibration_status_and_reference_interval(self):
        self.assertEqual(self.store.snapshot(1)["calibration_status"], "awaiting_first_reading")
        self.frame(1, 5000)
        self.anchor(2, 123)
        self.frame(3, 8139)
        self.assertEqual(self.store.snapshot(3)["calibration_status"], "using_initial_factor")
        self.frame(4, 8140)
        self.assertEqual(self.store.snapshot(4)["calibration_status"], "second_reading_due")
        self.anchor(5, 123)
        self.assertEqual(self.store.snapshot(5)["calibration_status"], "second_reading_due")
        self.anchor(6, 123.1)
        self.assertNotEqual(self.store.snapshot(6)["calibration_status"], "calibrated")
        self.frame(7, 11280)
        self.anchor(8, 123.2)
        view = self.store.snapshot(8)
        self.assertEqual((view["calibration_status"], view["reference_litres"], view["reference_pulses"]),
                         ("calibrated", 100, 3140))

    def test_gap_confirmation_and_factor(self):
        self.frame(1, 0)
        self.anchor(1, 100)
        self.frame(2, 3140)
        self.anchor(2, 100.1)
        with self.assertRaises(UnusualReading) as warning:
            self.anchor(3, 112.5)
        self.assertEqual(warning.exception.values["estimate"], "0.0")
        self.assertEqual(self.store.snapshot(3)["readings"], 2)
        self.store.record(3, 100.2, 4, confirm_unusual=True)
        self.frame(4, 6280)
        view = self.store.snapshot(4)
        self.assertAlmostEqual(view["factor"], 31.4)
        self.assertAlmostEqual(view["volume"], 100.3)
        self.frame(5, 3000, "0000000b", base=6280)
        self.anchor(5, 100.4)
        self.assertAlmostEqual(self.store.snapshot(5)["reference_litres"], 300)
        self.assertAlmostEqual(self.store.snapshot(5)["factor"], 9280 / 300)

    def test_calibration_across_restarts(self):
        self.frame(0, 0)
        self.anchor(0, 100)
        self.frame(HOUR, 4000)
        self.store.heartbeat(HOUR)
        self.store = Archive(self.store.path)
        self.store.init()
        self.store.resume(HOUR + 1)
        # The first reboot rolls back to an older flash checkpoint.
        self.frame(HOUR + 2, 800, "0000000b", base=3900)
        self.frame(2 * HOUR, 1200, "0000000c", base=4700)
        self.anchor(2 * HOUR, 100.15)
        self.frame(3 * HOUR, 3200, "0000000c", base=4700)
        end = 4 * HOUR
        _, a, b, revision, dirty = self.store.export_batch(end)
        self.store.acknowledge_export(a, b, revision, dirty)
        self.store.init()
        view = self.store.snapshot(end)
        self.assertEqual(view["calibration_status"], "calibrated")
        self.assertEqual(view["reference_pulses"], 6000)
        self.assertAlmostEqual(view["factor"], 40)
        self.assertAlmostEqual(view["volume"], 100.20)
        last = self.store.hours(2 * HOUR, end)[-1]
        self.assertAlmostEqual(last[2], 0.20)
        self.assertAlmostEqual(last[3], 0.64)
        self.assertIsNone(self.store.export_batch(end))

    def test_export_progress_survives_restart_and_concurrent_edit(self):
        for h in range(8):
            self.frame(h * HOUR, 3140 * h)
        self.anchor(0, 20)
        self.anchor(4 * HOUR, 20.4)
        end = 8 * HOUR
        _, a, b, revision, dirty = self.store.export_batch(end)
        self.store.acknowledge_export(a, b, revision, dirty)
        reopened = Archive(self.store.path)
        reopened.init()
        self.assertIsNone(reopened.export_batch(end))
        self.anchor(2 * HOUR, 20.23)
        _, a, b, revision, dirty = reopened.export_batch(end)
        self.assertEqual((a, b, dirty), (0, 5 * HOUR, True))
        self.store.set_price(HOUR, 4.0)
        self.store.acknowledge_export(a, b, revision, dirty)
        _, a, b, revision, dirty = reopened.export_batch(end)
        self.assertEqual((a, b), (0, end))
        reopened.acknowledge_export(a, b, revision, dirty)
        self.assertEqual(reopened.export_batch(9 * HOUR)[1:3], (end, 9 * HOUR))

    def test_global_factor_and_independent_segments(self):
        for t, n in [(10, 100), (30, 414), (50, 1042), (70, 1984), (90, 2612)]:
            self.frame(t, n)
        self.anchor(10, 120.049)
        self.assertAlmostEqual(self.store.snapshot(30)["volume"], 120.059)
        self.anchor(70, 120.099)
        self.anchor(50, 120.069)
        points = self.store.history(0, 100)["points"]
        self.assertAlmostEqual(points[1]["m3"], 120.049 + 0.020 / 3)
        self.assertAlmostEqual(points[-1]["m3"], 120.099 + 628 / (1884 / 50) / 1000)
        self.assertAlmostEqual(self.store.snapshot(100)["factor"], 1884 / 50)

    def test_reading_edit_page_and_errors(self):
        self.frame(1, 0)
        self.frame(2, 100)
        self.frame(3, 200)
        self.anchor(1, 10)
        self.anchor(3, 10.01)
        with self.assertRaises(ValueError):
            self.anchor(3, 10.02)
        self.anchor(3, 10.02, True)
        self.anchor(3, 10.02)
        with self.assertRaises(ValueError):
            self.anchor(2, 11)
        with self.assertRaises(ValueError):
            self.anchor(0, 0)
        self.assertEqual(self.store.history(1, 3, 2)["next_start_ms"], 3)
        self.assertEqual(self.store.history(3, 3)["points"][0]["m3"], 10.02)

    def test_reboots_duplicates_and_restored_checkpoints(self):
        self.frame(1, 60, base=100)
        self.frame(2, 60, base=100)
        self.store.ingest(3, None)
        self.frame(4, 101, base=100)
        self.frame(5, 4, "0000000b", base=175)
        self.frame(6, 6, "0000000b", base=175)
        self.frame(7, 3, "0000000c", base=185)
        self.assertEqual(self.store.snapshot(7)["pulses"], 201 + 4 + 2 + 4 + 3)
        self.assertEqual(len(self.store.history(1, 7)["points"]), 6)
        with self.assertRaises(ValueError):
            self.frame(8, 1, "0000000c", base=185)

    def test_prices_within_hour_and_recalibration(self):
        for t, pulses in [
            (1, 0),
            (HOUR - 1, 3140),
            (HOUR + 10, 6280),
            (HOUR + 20, 9420),
        ]:
            self.frame(t, pulses)
        self.anchor(1, 10)
        self.store.set_price(HOUR + 10, 4.0)
        self.store.set_price(HOUR + 11, 4.0)
        self.store.set_price(HOUR + 12, 0.0)
        rows = self.store.hours(0, 2 * HOUR)
        self.assertAlmostEqual(rows[0][3], 0.10 * 3.20)
        self.assertAlmostEqual(rows[1][3], 0.10 * 3.20 + 0.10 * 4.0)
        self.anchor(HOUR + 20, 10.330)
        updated = self.store.hours(0, 2 * HOUR)
        self.assertAlmostEqual(updated[0][3], 0.11 * 3.20)
        self.assertAlmostEqual(updated[1][3], 0.11 * 3.20 + 0.11 * 4.0)
        self.assertEqual(self.store.hours(HOUR, 2 * HOUR), updated[1:])
        self.assertEqual(self.store.snapshot(HOUR)["price"], 3.2)
        self.assertEqual(self.store.snapshot(HOUR + 10)["price"], 4.0)
        self.assertEqual(self.store.snapshot(HOUR + 12)["price"], 0)

    def test_price_before_first_reading(self):
        self.frame(10, 849)
        self.anchor(10, 120.64)
        self.store.init()
        self.assertEqual(self.store.snapshot(11)["volume"], 120.64)
        self.assertEqual(self.store.snapshot(11)["price"], 3.2)
        self.store.set_price(1, 4.5)
        self.frame(20, 849 + 314)
        self.assertAlmostEqual(self.store.hours(0, HOUR)[0][3], 0.01 * 4.5)

    def test_missing_data_stays_visible(self):
        self.frame(1, 40)
        self.anchor(1, 10)
        self.store.ingest(HOUR, None)
        with self.assertRaises(ValueError):
            self.anchor(HOUR + 50, 10.05)
        self.frame(2 * HOUR, 40)
        self.store.record(2 * HOUR + 5, 10.12, 3 * HOUR, confirm_unusual=True)
        hours = self.store.hours(0, 3 * HOUR)
        self.assertIsNone(hours[1][1])
        self.assertEqual(hours[1][2], 0)
        self.assertAlmostEqual(hours[-1][2], 0.12)
        self.assertAlmostEqual(self.store.snapshot(3 * HOUR)["unallocated_m3"], 0.12)
        self.assertIn(
            "without pulses",
            self.store.history(2 * HOUR + 5, 2 * HOUR + 6)["points"][0]["status"],
        )

    def test_abrupt_shutdown(self):
        self.frame(1, 0)
        self.anchor(2, 1)
        self.store.heartbeat(70)
        self.store.resume(100)
        self.frame(101, 50)
        with self.assertRaises(ValueError):
            self.anchor(80, 1.001)
        self.assertIn(
            "timing unknown", self.store.history(101, 101)["points"][0]["status"]
        )

    def test_synthetic_calibration_and_hour_boundaries(self):
        self.frame(10, 1000)
        self.anchor(10, 120.049)
        self.frame(HOUR, 1000 + 6000)
        self.anchor(HOUR + 1, 120.249)
        self.assertAlmostEqual(self.store.snapshot(2 * HOUR)["factor"], 6000 / 200)
        h = self.store.hours(0, 2 * HOUR)
        self.assertEqual(h[0][2], 0)
        self.assertEqual(h[1][2], 0.200)

    def test_journal_keeps_original_estimate(self):
        from model import deviation

        self.frame(10, 0)
        self.anchor(10, 100.0)
        self.frame(20, 314)
        self.anchor(20, 100.020)
        self.assertEqual(self.store.journal()[0]["litres"], -10)
        self.assertEqual(self.store.journal()[0]["percent"], -50)
        self.store.record(20, 100.015, 21, True, 100.020)
        row = self.store.journal()[0]
        self.assertAlmostEqual(row["estimate"], 100.010)
        self.assertEqual(row["litres"], -5)
        with self.assertRaises(ValueError):
            self.store.record(20, 100.020, 21, True, 100.020)
        self.assertIsNone(self.store.journal(20)[0]["percent"])
        self.assertEqual(deviation(1.0, 1.0, 1.0), (0.0, None))

    def test_explicit_future_tariff_survives_backdated_edit(self):
        self.frame(1, 0)
        self.anchor(1, 1.0)
        self.frame(HOUR + 20, 31400)
        self.frame(2 * HOUR + 20, 62800)
        self.store.set_price(2 * HOUR, 3.2, True)
        self.store.set_price(HOUR, 4.0, True)
        self.assertEqual(self.store.hours(0, 3 * HOUR)[-1][3], 7.2)
        self.store.set_price(HOUR, 0.0, True)
        self.assertEqual(self.store.hours(0, 3 * HOUR)[-1][3], 3.2)

    def test_flow_and_one_continuous_episode(self):
        from model import Flow, continuous_use

        flow = Flow()
        flow.observe(0, "a", 1000)
        self.assertIsNone(flow.rate(100, 100))
        flow.observe(15_000, "a", 1100)
        self.assertEqual(flow.rate(60_000, 100), 1)
        flow.observe(70_000, None, 1100)
        flow.observe(71_000, "b", 9000)
        self.assertEqual(flow.rate(131_000, 100), 0)

        self.frame(0, 0)
        for t in range(15_000, 2 * HOUR, 15_000):
            first, last = self.store.ingest(t, f"0000000a:0:{t}")
        self.assertFalse(continuous_use(t, first, last, 2 * HOUR))
        self.store.ingest(t + 1, None)
        reopened = Archive(self.store.path)
        reopened.init()
        first, last = reopened.ingest(t + 30_000, "0000000b:0:7")
        self.assertTrue(continuous_use(t + 30_000, first, last, 2 * HOUR))
        self.assertFalse(continuous_use(last + 60_001, first, last, 2 * HOUR))
        reopened.ingest(last + 60_002, None)
        episode = reopened.ingest(last + 120_000, "0000000c:0:200")
        self.assertFalse(continuous_use(last + 120_000, *episode, 2 * HOUR))
        self.assertEqual(reopened.ingest(last + 125_000, "0000000c:0:201"),
                         (last + 125_000, last + 125_000))

    def test_suspicious_interval_and_approval_are_separate_from_reading(self):
        self.frame(1, 0)
        self.anchor(1, 100)
        self.frame(2, 1)
        old, new, status, _, _ = self.store.record(2, 100.099, 2)
        self.assertEqual((old, new, status), (31.4, 31.4, "withheld"))
        self.frame(3, 11)
        self.assertAlmostEqual(self.store.snapshot(3)["volume"], 100.099 + 10 / 31400)
        self.assertEqual(self.store.snapshot(3)["readings"], 2)
        self.assertEqual(self.store.record(2, 100.099, 3, use_for_calibration=True)[2], "approved")
        self.assertAlmostEqual(self.store.snapshot(3)["factor"], 1 / 99)
        self.store.record(1, 99.999, 3, replace=True)
        self.assertAlmostEqual(self.store.snapshot(3)["factor"], 31.4)
        self.store.record(2, 100.099, 3, use_for_calibration=True)
        self.frame(4, 15)
        self.store.record(4, 100.1, 4, confirm_unusual=True)
        self.assertEqual(self.store.snapshot(4)["reference_pulses"], 1)

    def test_replacement_reader_starts_at_its_first_observed_count(self):
        self.frame(1, 1000)
        self.anchor(1, 10)
        self.store.ingest(2, None, "replacement")
        self.store.resume(3)
        self.store.ingest(4, "0000000a:100000:40000", "replacement")
        self.assertEqual(self.store.snapshot(4)["pulses"], 1000)
        self.store.ingest(5, "0000000a:100000:40010", "replacement")
        self.store.ingest(6, "0000000b:140010:3", "replacement")
        self.assertEqual(self.store.snapshot(6)["pulses"], 1013)
        self.assertAlmostEqual(self.store.snapshot(6)["volume"], 10 + 13 / 31400)
