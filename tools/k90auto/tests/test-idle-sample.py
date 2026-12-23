#!/usr/bin/env python3
"""Check power validity and process identity in the idle report."""
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location("idle_sample", Path(__file__).resolve().parents[1] / "idle-sample.py")
idle_sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(idle_sample)


class IdleSampleTests(unittest.TestCase):
    def power(self, *samples, limit=96, duration_s=5):
        return idle_sample.power_report("\n".join([
            f"{idle_sample.POWER_REPORT} = active=0 rows={len(samples)} limit={limit}",
            idle_sample.POWER_COLUMNS, *samples,
        ]), duration_s)

    def test_usb_and_battery_discharge_contribute_to_load(self):
        report = self.power("1000 10000 5000000 800000 4400000 -100000 4215 100 100 1 4 0",
                            "6000 15000 5000000 600000 4400000 0 4210 100 100 1 4 0")
        self.assertEqual(report["usb_w"], 3.5)
        self.assertEqual(report["battery_w"], -0.22)
        self.assertEqual(report["estimated_load_w"], 3.72)

    def test_invalid_usb_and_charge_transitions_leave_raw_samples_only(self):
        baseline = "1000 10000 5000000 800000 4400000 0 4215 100 100 1 4 0"
        for row, limit in (
            ("6000 15000 0 0 4400000 -100000 4210 100 100 1 4 0", 96),
            ("6000 15000 5000000 800000 4400000 100000 4210 100 100 1 1 0", 96),
            ("6000 15000 5000000 800000 0 0 4210 100 100 1 4 0", 96),
            ("6000 15000 5000000 800000 4400000 0 4210 100 100 1 4 0", 2),
        ):
            with self.subTest(row=row, limit=limit):
                report = self.power(baseline, row, limit=limit)
                self.assertFalse(report["full_usb_window"])
                self.assertEqual(len(report["samples"]), 2)
                self.assertNotIn("estimated_load_w", report)

    def test_partial_or_gapped_power_window_has_no_average(self):
        first = "1000 10000 5000000 800000 4400000 0 4215 100 100 1 4 0"
        for last in ("6000 15000", "31000 40000"):
            with self.subTest(last=last):
                report = self.power(first, f"{last} 5000000 600000 4400000 0 4210 100 100 1 4 0",
                                    duration_s=30)
                self.assertFalse(report["full_usb_window"])
                self.assertNotIn("estimated_load_w", report)

    def test_mismatched_sample_count_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            idle_sample.power_report(f"{idle_sample.POWER_REPORT} = active=0 rows=1 limit=96\n"
                                     f"{idle_sample.POWER_COLUMNS}\n", 5)

    def test_reused_pid_does_not_contribute_to_process_io(self):
        before = "io 101 500 100 200 300 Cloud Service\nio 102 400 1 2 3 wifid\n"
        after = "io 101 500 150 260 250 Cloud Service\nio 102 900 600 700 800 wifid\n"
        self.assertEqual(idle_sample.process_io_delta(before, after), [
            {"pid": 101, "name": "Cloud Service", "disk_read_bytes": 50,
             "disk_write_bytes": 60, "logical_write_bytes": -50},
        ])


if __name__ == "__main__":
    unittest.main()
