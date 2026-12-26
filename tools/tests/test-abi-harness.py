#!/usr/bin/env python3
"""Host tests for tools/abi (two-way comparator unit tests, Mac XNU baselines, HackiOS probes)."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ABI_DIR = ROOT / "tools/abi"

spec = importlib.util.spec_from_file_location("abi_compare", ABI_DIR / "abi_compare.py")
abi_compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abi_compare)


class AbiCompareUnitTest(unittest.TestCase):
    def test_parse_records_valid_and_invalid(self):
        recs = abi_compare.parse_records("noise line\n@ a: 1\n@ b.c: two: words\n@ __end__: ok\n")
        self.assertEqual(recs, {"a": "1", "b.c": "two: words"})

        with self.assertRaises(abi_compare.AbiParseError):
            abi_compare.parse_records("@ a: 1\n")  # missing __end__
        with self.assertRaises(abi_compare.AbiParseError):
            abi_compare.parse_records("@ a: 1\n@ a: 2\n@ __end__: ok\n")  # duplicate key
        with self.assertRaises(abi_compare.AbiParseError):
            abi_compare.parse_records("@ malformed\n@ __end__: ok\n")
        with self.assertRaises(abi_compare.AbiParseError):
            abi_compare.parse_records("@ a: 1\n@ __end__: ok\n@ after: 2\n")

    def test_two_way_deviations_catch_regressions_and_stale_entries(self):
        exp = {"k1": "mac1", "k2": "mac2", "k3": "mac3"}
        devs = abi_compare.parse_deviations(
            "# comment\n"
            "p | k2 | hack2 | intentional difference\n"
        )

        # 1. Clean pass with expected deviation
        errs, matched = abi_compare.compare_probe("p", exp, {"k1": "mac1", "k2": "hack2", "k3": "mac3"}, devs)
        self.assertEqual(errs, [])
        self.assertEqual(matched, 1)

        # 2. Undocumented regression fails
        errs, _ = abi_compare.compare_probe("p", exp, {"k1": "wrong", "k2": "hack2", "k3": "mac3"}, devs)
        self.assertTrue(any("mismatch on 'k1'" in e for e in errs), errs)

        # 3. Stale deviation (HackiOS now matches Mac baseline) MUST fail
        errs, _ = abi_compare.compare_probe("p", exp, {"k1": "mac1", "k2": "mac2", "k3": "mac3"}, devs)
        self.assertTrue(any("stale deviation for key 'k2'" in e for e in errs), errs)

        # 4. Deviation changed to a third value MUST fail
        errs, _ = abi_compare.compare_probe("p", exp, {"k1": "mac1", "k2": "third", "k3": "mac3"}, devs)
        self.assertTrue(any("deviation changed on 'k2'" in e for e in errs), errs)

        # 5. Orphan deviation key not present in expected MUST fail
        orphan_devs = abi_compare.parse_deviations("p | ghost | x | no such key\n")
        errs, _ = abi_compare.compare_probe("p", exp, exp, orphan_devs)
        self.assertTrue(any("orphan deviation for key 'ghost'" in e for e in errs), errs)

        # 6. Missing and extra keys fail
        errs, _ = abi_compare.compare_probe("p", exp, {"k1": "mac1", "k2": "hack2", "extra": "z"}, devs)
        self.assertTrue(any("missing key 'k3'" in e for e in errs), errs)
        self.assertTrue(any("unexpected extra key 'extra'" in e for e in errs), errs)

        # 7. strict_xnu ignores deviations and requires exact Mac baseline
        errs, _ = abi_compare.compare_probe("p", exp, exp, devs, strict_xnu=True)
        self.assertEqual(errs, [])
        errs, _ = abi_compare.compare_probe("p", exp, {"k1": "mac1", "k2": "hack2", "k3": "mac3"}, devs, strict_xnu=True)
        self.assertTrue(any("mismatch on 'k2'" in e for e in errs), errs)


class AbiLiveProbesTest(unittest.TestCase):
    def test_host_probes_against_mac_baselines(self):
        if sys.platform != "darwin":
            self.skipTest("macOS required for APFS + Metal host ABI probes")
        # 1. Verify Mac XNU baselines still hold strictly (0 deviations)
        res_xnu = subprocess.run(
            [sys.executable, str(ABI_DIR / "run-abi.py"), "xnu"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_xnu.returncode, 0, msg=res_xnu.stdout + res_xnu.stderr)

        # 2. Verify HackiOS host implementations (real kernel apfs_write.c + real AnnibaleMetal methods)
        res_host = subprocess.run(
            [sys.executable, str(ABI_DIR / "run-abi.py"), "host"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_host.returncode, 0, msg=res_host.stdout + res_host.stderr)

        # 3. Verify arm64e iOS probe binaries cross-compile cleanly with Xcode iphoneos SDK
        with tempfile.TemporaryDirectory(prefix="abi-ios-build-") as td:
            res_ios = subprocess.run(
                [sys.executable, str(ABI_DIR / "run-abi.py"), "build-ios", "--ios-out", td],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_ios.returncode, 0, msg=res_ios.stdout + res_ios.stderr)
            for name in ("abi_apfs_write", "abi_apfs_clone", "abi_metal_caps", "abi_el0_timer"):
                self.assertTrue((Path(td) / name).is_file(), f"missing built iOS binary {name}")
            # Verify abi_el0_timer actually emits both MRS instructions (no Darwin ';' comment bug)
            dis = subprocess.check_output(["xcrun", "objdump", "-d", str(Path(td) / "abi_el0_timer")], text=True)
            self.assertIn("CNTFRQ_EL0", dis.upper())
            self.assertIn("CNTVCT_EL0", dis.upper())


if __name__ == "__main__":
    unittest.main()
