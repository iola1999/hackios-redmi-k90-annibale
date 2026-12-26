#!/usr/bin/env python3
"""Offline unit tests for tools/k90auto/triage-log.py."""
import gzip
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("triage_log", TOOLS / "triage-log.py")
triage_log = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(triage_log)


SAMPLE_LOG = "\r\n".join([
    "2026-12-27 01:00:01.000+0800 SpringBoard[41:10] booting",
    "System shell connected: <BKSystemShellClient: 0x1; SpringBoard.41; 0>",
    # Two identical usertraps under different ASLR slides must merge into one cluster
    "usertrap: Preferences[62] exception 1 code 0x1 0x0: pc 0x1a0004120 lr 0x1a0004000 sp 0x16f000, shared cache slide 0x10000000",
    'usertrap:   x0 -> "selector not found on target"',
    "usertrap:   called from 0x1a0004010",
    "usertrap: Preferences[99] exception 1 code 0x1 0x0: pc 0x1b0004120 lr 0x1b0004000 sp 0x16e000, shared cache slide 0x20000000",
    'usertrap:   x0 -> "selector not found on target"',
    "usertrap:   called from 0x1b0004010",
    # userabort preceded by libc++abi hint
    "libc++abi: terminating due to uncaught exception of type NSException",
    "userabort: audiomxd[87] aborts, shared cache slide 0x10000000; called from: 0x1a1234000 0x1a1234100",
    # Payload abort, SIGKILL, and jetsam
    "terminate_with_payload pid 77 (WeatherWidget) namespace 10 code 0xdead0001: watchdog timeout",
    "cameracaptured[55] exited due to SIGKILL (signal 9)",
    "memorystatus: killing_highwater_process pid 120 [MobileSafari] (highwater 1) - memorystatus_available_pages: 400",
    # SpringBoard restart loop
    "No system apps remain. Waiting for one to spawn.",
    "System shell connected: <BKSystemShellClient: 0x2; SpringBoard.144; 0>",
    # GPU hang & SMMU fault
    "adreno8: HFI fatal message from GMU; submissions closed",
    "adreno8: page fault at 0x0000007012340000 fsr=0x402",
    "AIRFAIL begin main_vs main_fs",
    # PMIC PON reset & APFS error
    "pmic-pon: last: reset trigger PS_HOLD (0x84) reset type HARD_RESET",
    "apfs: write extent 0x123456 failed: EIO",
]) + "\r\n"


SAMPLE_IPS = (
    json.dumps({"app_name": "DemoApp", "bug_type": "309"})
    + "\n"
    + json.dumps({
        "procName": "DemoApp",
        "exception": {"type": "EXC_CRASH", "signal": "SIGABRT"},
        "termination": {"namespace": "SIGNAL", "code": 6, "indicator": "Abort trap: 6"},
        "faultingThread": 0,
        "usedImages": [{"name": "libsystem_kernel.dylib"}],
        "threads": [{"frames": [{"imageIndex": 0, "imageOffset": 0x1234}]}],
    })
    + "\n"
)


class TriageLogTests(unittest.TestCase):
    def test_clusters_unslid_usertrap_userabort_kills_gpu_pon_and_restarts(self):
        with tempfile.TemporaryDirectory() as tmp:
            ips = Path(tmp) / "DemoApp-2026-12-27.ips"
            ips.write_text(SAMPLE_IPS, encoding="utf-8")
            bad_ips = Path(tmp) / "corrupt.ips"
            bad_ips.write_text("not-json\n", encoding="utf-8")

            res = triage_log.triage_text(SAMPLE_LOG.replace("\r\n", "\n"), ips_files=[ips, bad_ips])

        traps = dict(res["buckets"]["usertrap"])
        self.assertEqual(len(traps), 1)
        trap_key, trap_cnt = next(iter(traps.items()))
        self.assertEqual(trap_cnt, 2)
        self.assertIn("Preferences", trap_key)
        self.assertIn("dsc+0x190004120", trap_key)
        self.assertIn("selector not found on target", trap_key)

        aborts = dict(res["buckets"]["userabort"])
        self.assertEqual(len(aborts), 1)
        abort_key = next(iter(aborts))
        self.assertIn("audiomxd", abort_key)
        self.assertIn("dsc+0x191234000", abort_key)
        self.assertIn("libc++abi:", abort_key)

        ips_bucket = dict(res["buckets"]["ips_crashes"])
        self.assertEqual(
            ips_bucket,
            {"DemoApp  EXC_CRASH/SIGABRT term=SIGNAL:0x6(Abort trap: 6)  at libsystem_kernel.dylib+0x1234": 1},
        )

        self.assertEqual(res["totals"]["payload_and_kills"], 3)
        self.assertEqual(res["totals"]["gpu_faults"], 3)
        self.assertEqual(res["totals"]["pon_and_panics"], 2)
        self.assertEqual(res["restarts"], {"SpringBoard": [41, 144]})
        self.assertEqual(res["totals"]["no_system_apps"], 1)

    def test_cli_round_dir_gzip_baseline_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_dir = root / "round-head" / "run"
            run_dir.mkdir(parents=True)
            with gzip.open(run_dir / "s000.log.gz", "wb") as gz:
                gz.write(b"\x00" + SAMPLE_LOG.encode("utf-8"))
            (root / "round-head" / "DemoApp.ips").write_text(SAMPLE_IPS, encoding="utf-8")

            base_log = root / "base.log"
            base_log.write_text(
                "adreno8: HFI fatal message from GMU; submissions closed\n"
                "adreno8: HFI fatal message from GMU; submissions closed\n"
                "AIRFAIL begin old_vs old_fs\n",
                encoding="utf-8",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(TOOLS / "triage-log.py"),
                    str(root / "round-head"),
                    "--ips",
                    str(root / "round-head"),
                    "--baseline",
                    str(base_log),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("usertrap=2 userabort=1 ips=1 kills=3 gpu=3 pon_panic=2 restarts=1", proc.stdout)
            self.assertIn("GONE", proc.stdout)
            self.assertIn("NEW", proc.stdout)
            self.assertIn("-1)", proc.stdout)

            proc_json = subprocess.run(
                [sys.executable, str(TOOLS / "triage-log.py"), str(root / "round-head"), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc_json.stdout)
            self.assertEqual(payload["totals"]["usertrap"], 2)
            self.assertEqual(payload["restarts"]["SpringBoard"], [41, 144])


if __name__ == "__main__":
    unittest.main()
