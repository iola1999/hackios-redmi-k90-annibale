#!/usr/bin/env python3
"""Offline unit tests for tools/k90auto/bench-compare.py."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("bench_compare", TOOLS / "bench-compare.py")
bench_compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench_compare)


class BenchCompareTests(unittest.TestCase):
    def test_interleaved_order_warmup_and_summary_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "order.txt"
            script = root / "fake_bench.py"
            script.write_text(
                "import sys\n"
                "tag, trace, val = sys.argv[1], sys.argv[2], sys.argv[3]\n"
                "with open(trace, 'a') as f: f.write(tag + '\\n')\n"
                "print(f'scroll_frame {val} ms')\n"
                "print('launch_app 100.0 ms')\n",
                encoding="utf-8",
            )
            summary_md = root / "summary.md"
            base_cmd = f"{sys.executable} {script} BASE {trace} 10.0"
            head_cmd = f"{sys.executable} {script} HEAD {trace} 10.5"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(TOOLS / "bench-compare.py"),
                    "--rounds", "4",
                    "--warmup", "1",
                    "--limit", "10.0",
                    "--unit", "ms",
                    "--summary", str(summary_md),
                    "--base-cmd", base_cmd,
                    "--head-cmd", head_cmd,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            order = trace.read_text(encoding="utf-8").splitlines()
            # 1 warmup on BASE, then 4 interleaved rounds: B H, H B, B H, H B
            self.assertEqual(order, ["BASE", "BASE", "HEAD", "HEAD", "BASE", "BASE", "HEAD", "HEAD", "BASE"])
            self.assertIn("no regression beyond 10%", proc.stdout)
            md = summary_md.read_text(encoding="utf-8")
            self.assertIn("| scroll_frame |", md)
            self.assertIn("interleaved BASE/HEAD, HEAD/BASE", md)

    def test_dual_gate_requires_both_median_and_best_strictly_over_limit(self):
        # Exact boundary (+15.0% on both): Decimal arithmetic must NOT trigger regression
        base = [{"op": Decimal("10.0")} for _ in range(3)]
        head_exact = [{"op": Decimal("11.5")} for _ in range(3)]
        _, reg = bench_compare.compare_series(base, head_exact, 15.0)
        self.assertEqual(reg, [])

        # Median regresses (+20%), fastest does not (+5%) -> PASS (noisy host load)
        head_noisy = [{"op": Decimal("10.5")}, {"op": Decimal("12.0")}, {"op": Decimal("12.5")}]
        _, reg = bench_compare.compare_series(base, head_noisy, 15.0)
        self.assertEqual(reg, [])

        # Fastest regresses (+20%), median does not (+10%) -> PASS (impossible if ordered, test opposite:
        # base has one lucky 8.0 run -> base fastest 8.0, median 10.0; head has 10.0, 10.5, 11.0)
        base_lucky = [{"op": Decimal("8.0")}, {"op": Decimal("10.0")}, {"op": Decimal("10.0")}]
        head_steady = [{"op": Decimal("10.0")}, {"op": Decimal("10.5")}, {"op": Decimal("11.0")}]
        _, reg = bench_compare.compare_series(base_lucky, head_steady, 15.0)
        self.assertEqual(reg, [])

        # Both median (+20%) and fastest (+16%) regress strictly over 15% -> FAIL
        head_bad = [{"op": Decimal("11.6")}, {"op": Decimal("12.0")}, {"op": Decimal("12.4")}]
        rows, reg = bench_compare.compare_series(base, head_bad, 15.0)
        self.assertEqual(reg, ["op"])
        self.assertTrue(rows[0]["regressed"])

    def test_higher_is_better_and_offline_uifps_json(self):
        def make_uifps(fps_val):
            return json.dumps({
                "scenes": {
                    "desktop": {
                        "subgroups": {
                            "all": {
                                "moving": {"fps": fps_val, "p95_ms": 8.33},
                                "post_release": {"fps": fps_val, "p95_ms": 8.33},
                            }
                        }
                    }
                }
            })

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b1, b2 = root / "b1.json", root / "b2.json"
            h1, h2 = root / "h1.json", root / "h2.json"
            b1.write_text(make_uifps(118.0), encoding="utf-8")
            b2.write_text(make_uifps(116.0), encoding="utf-8")
            h1.write_text(make_uifps(95.0), encoding="utf-8")
            h2.write_text(make_uifps(96.0), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(TOOLS / "bench-compare.py"),
                    "--higher-is-better",
                    "--limit", "10.0",
                    "--json",
                    "--base-runs", str(b1), str(b2),
                    "--head-runs", str(h1), str(h2),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout)
            self.assertIn("desktop.moving.fps", payload["regressed"])
            self.assertIn("desktop.post_release.fps", payload["regressed"])

    def test_rejects_invalid_numbers_duplicates_and_mismatched_sets(self):
        for bad_text in (
            "",
            "op nan ms\n",
            "op inf ms\n",
            "op 0 ms\n",
            "op -3.5 ms\n",
            "op 1.0 ms\nop 2.0 ms\n",
        ):
            with self.assertRaises(ValueError):
                bench_compare.parse_metrics(bad_text)

        with self.assertRaises(ValueError):
            bench_compare.compare_series(
                [{"a": Decimal("1"), "b": Decimal("2")}],
                [{"a": Decimal("1")}],
                15.0,
            )


if __name__ == "__main__":
    unittest.main()
