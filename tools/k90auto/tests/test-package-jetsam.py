#!/usr/bin/env python3
"""Host tests for package_jetsam.py and 23G90 no-SEP daemon / jetsamproperties invariants."""
import os
import plistlib
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/k90auto"))
import package_jetsam  # noqa: E402


def sample_jetsam_plist():
    return {
        "Version4": {
            "System": {"Default": {"Global": {}}, "Override": {"Global": {"UserReclaimableLimit": 58}}},
            "Daemon": {
                "Default": {"Global": {}},
                "Override": {
                    "Global": {"JetsamPriority": 40},
                    "com.apple.iconservices.iconservicesagent": {
                        "ActiveSoftMemoryLimit": 1124,
                        "InactiveHardMemoryLimit": 15,
                        "JetsamPriority": 140,
                    },
                    "com.apple.lsd": {
                        "ActiveSoftMemoryLimit": 16,
                        "InactiveHardMemoryLimit": 12,
                        "JetsamPriority": 140,
                    },
                },
            },
            "Extension": {
                "Default": {"Global": {}},
                "Override": {
                    "Global": {"ThreadLimit": 32},
                    "com.apple.keyboard-service": {
                        "ActiveHardMemoryLimit": 177,
                        "InactiveHardMemoryLimit": 177,
                        "JetsamPriority": 80,
                    },
                },
            },
            "XPCService": {
                "Default": {"Global": {}},
                "Override": {
                    "Global": {"ActiveSoftMemoryLimit": 6, "InactiveHardMemoryLimit": 6},
                    "com.apple.NTKFaceSnapshotService": {
                        "ActiveSoftMemoryLimit": 150,
                        "InactiveHardMemoryLimit": 150,
                    },
                },
            },
        }
    }


class PackageJetsamTest(unittest.TestCase):
    def test_stage_and_verify_synthetic_jetsamproperties(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "rootfs"
            src_ld = root / "System/Library/LaunchDaemons"
            src_ld.mkdir(parents=True)
            jp_name = "com.apple.jetsamproperties.V57.plist"
            (src_ld / jp_name).write_bytes(plistlib.dumps(sample_jetsam_plist(), fmt=plistlib.FMT_BINARY))
            # Regular daemon plist must not be staged by stage_jetsam_properties.
            (src_ld / "com.apple.demo.plist").write_bytes(plistlib.dumps({
                "Label": "com.apple.demo", "Program": "/usr/libexec/demo",
            }, fmt=plistlib.FMT_BINARY))

            dest = Path(td) / "dest/LaunchDaemons"
            staged = package_jetsam.stage_jetsam_properties(root, dest)
            self.assertEqual(staged, [jp_name])
            self.assertTrue((dest / jp_name).is_file())
            self.assertFalse((dest / "com.apple.demo.plist").exists())
            mode = stat.S_IMODE((dest / jp_name).stat().st_mode)
            self.assertEqual(mode & 0o022, 0)
            staged_doc = plistlib.loads((dest / jp_name).read_bytes())
            icon_cfg = staged_doc["Version4"]["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]
            self.assertEqual(icon_cfg["InactiveHardMemoryLimit"], 256)
            self.assertEqual(icon_cfg["ActiveSoftMemoryLimit"], 1124)
            self.assertEqual(icon_cfg["JetsamPriority"], 140)
            jpeg_cfg = staged_doc["Version4"]["Daemon"]["Override"]["com.annibale.jpegd"]
            self.assertEqual(jpeg_cfg["ActiveSoftMemoryLimit"], 256)
            self.assertEqual(jpeg_cfg["InactiveHardMemoryLimit"], 256)
            self.assertEqual(jpeg_cfg["JetsamPriority"], 140)
            gp_cfg = staged_doc["Version4"]["Daemon"]["Override"]["com.apple.gamepolicyd"]
            self.assertEqual(gp_cfg["ActiveSoftMemoryLimit"], 48)
            self.assertEqual(gp_cfg["InactiveHardMemoryLimit"], 32)
            ch_cfg = staged_doc["Version4"]["Daemon"]["Override"]["com.apple.CallHistorySyncHelper"]
            self.assertEqual(ch_cfg["ActiveSoftMemoryLimit"], 48)
            self.assertEqual(ch_cfg["InactiveHardMemoryLimit"], 32)
            kb_cfg = staged_doc["Version4"]["Extension"]["Override"]["com.apple.keyboard-service"]
            self.assertEqual(kb_cfg["ActiveHardMemoryLimit"], 512)
            self.assertEqual(kb_cfg["InactiveHardMemoryLimit"], 384)
            self.assertEqual(kb_cfg["ThreadLimit"], 64)
            self.assertEqual(kb_cfg["JetsamPriority"], 80)
            ntk_cfg = staged_doc["Version4"]["XPCService"]["Override"]["com.apple.NTKFaceSnapshotService"]
            self.assertEqual(ntk_cfg["ActiveSoftMemoryLimit"], 256)
            self.assertEqual(ntk_cfg["InactiveHardMemoryLimit"], 192)
            # Re-applying is idempotent.
            self.assertEqual(package_jetsam.apply_k90_jetsam_overrides(staged_doc), [])
            # Unrelated daemon limits remain untouched.
            self.assertEqual(
                staged_doc["Version4"]["Daemon"]["Override"]["com.apple.lsd"]["InactiveHardMemoryLimit"],
                12,
            )

            # Minimal synthetic plist without optional XPCService still stages cleanly.
            doc_no_xpc = sample_jetsam_plist()
            del doc_no_xpc["Version4"]["XPCService"]
            patched_no_xpc = package_jetsam.apply_k90_jetsam_overrides(doc_no_xpc)
            self.assertIn("com.apple.keyboard-service", patched_no_xpc)
            self.assertNotIn("com.apple.NTKFaceSnapshotService", patched_no_xpc)

            # Unlimited (-1) or already-higher limits must not be lowered.
            doc_unlim = sample_jetsam_plist()
            doc_unlim["Version4"]["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]["InactiveHardMemoryLimit"] = -1
            for lbl in ("com.annibale.jpegd", "com.apple.gamepolicyd", "com.apple.CallHistorySyncHelper"):
                doc_unlim["Version4"]["Daemon"]["Override"][lbl] = {
                    "ActiveSoftMemoryLimit": -1,
                    "InactiveHardMemoryLimit": -1,
                    "JetsamPriority": 140,
                }
            doc_unlim["Version4"]["Extension"]["Override"]["com.apple.keyboard-service"] = {
                "ActiveHardMemoryLimit": -1,
                "InactiveHardMemoryLimit": -1,
                "ThreadLimit": 128,
            }
            doc_unlim["Version4"]["XPCService"]["Override"]["com.apple.NTKFaceSnapshotService"] = {
                "ActiveSoftMemoryLimit": -1,
                "InactiveHardMemoryLimit": -1,
            }
            self.assertEqual(package_jetsam.apply_k90_jetsam_overrides(doc_unlim), [])
            self.assertEqual(
                doc_unlim["Version4"]["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]["InactiveHardMemoryLimit"],
                -1,
            )
            doc_high = sample_jetsam_plist()
            doc_high["Version4"]["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]["InactiveHardMemoryLimit"] = 512
            for lbl in ("com.annibale.jpegd", "com.apple.gamepolicyd", "com.apple.CallHistorySyncHelper"):
                doc_high["Version4"]["Daemon"]["Override"][lbl] = {
                    "ActiveSoftMemoryLimit": 512,
                    "InactiveHardMemoryLimit": 512,
                    "JetsamPriority": 160,
                }
            doc_high["Version4"]["Extension"]["Override"]["com.apple.keyboard-service"] = {
                "ActiveHardMemoryLimit": 1024,
                "InactiveHardMemoryLimit": 768,
                "ThreadLimit": 128,
            }
            doc_high["Version4"]["XPCService"]["Override"]["com.apple.NTKFaceSnapshotService"] = {
                "ActiveSoftMemoryLimit": 512,
                "InactiveHardMemoryLimit": 512,
            }
            self.assertEqual(package_jetsam.apply_k90_jetsam_overrides(doc_high), [])
            self.assertEqual(
                doc_high["Version4"]["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]["InactiveHardMemoryLimit"],
                512,
            )
            self.assertEqual(
                doc_high["Version4"]["Daemon"]["Override"]["com.annibale.jpegd"]["ActiveSoftMemoryLimit"],
                512,
            )

            after = {"/LaunchDaemons/" + jp_name: {"sha256": "abc"}}
            cache_ok = {"LaunchDaemons": {"/System/Library/LaunchDaemons/com.apple.demo.plist": {"Label": "com.apple.demo"}}}
            package_jetsam.verify_jetsam_properties_staged(after, cache_ok, staged)

            cache_bad = {"LaunchDaemons": {"/System/Library/LaunchDaemons/" + jp_name: {}}}
            with self.assertRaisesRegex(AssertionError, "must not be registered as a launchd job"):
                package_jetsam.verify_jetsam_properties_staged(after, cache_bad, staged)

            with self.assertRaisesRegex(AssertionError, "missing from packed root.apfs"):
                package_jetsam.verify_jetsam_properties_staged({}, cache_ok, staged)

    def test_rejects_malformed_jetsamproperties(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "rootfs"
            src_ld = root / "System/Library/LaunchDaemons"
            src_ld.mkdir(parents=True)
            (src_ld / "com.apple.jetsamproperties.V57.plist").write_bytes(
                plistlib.dumps({"BadKey": {}}, fmt=plistlib.FMT_BINARY)
            )
            with self.assertRaisesRegex(ValueError, "missing Version4"):
                package_jetsam.stage_jetsam_properties(root, Path(td) / "dest")

            (src_ld / "com.apple.jetsamproperties.V57.plist").write_bytes(
                plistlib.dumps({"Version4": {"System": {}}}, fmt=plistlib.FMT_BINARY)
            )
            with self.assertRaisesRegex(ValueError, "missing sections"):
                package_jetsam.stage_jetsam_properties(root, Path(td) / "dest")

    def test_real_23g90_rootfs_when_present(self):
        rootfs = ROOT / "hackios-xnu-userland/ios26/rootfs"
        if not (rootfs / "System/Library/LaunchDaemons/com.apple.jetsamproperties.V57.plist").is_file():
            self.skipTest("23G90 rootfs not extracted locally")

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "LaunchDaemons"
            staged = package_jetsam.stage_jetsam_properties(rootfs, dest)
            self.assertEqual(staged, ["com.apple.jetsamproperties.V57.plist"])
            doc = plistlib.loads((dest / staged[0]).read_bytes())
            v4 = doc["Version4"]
            self.assertGreaterEqual(len(v4["Daemon"]["Override"]), 600)
            self.assertGreaterEqual(len(v4["Extension"]["Override"]), 150)
            self.assertEqual(v4["System"]["Override"]["Global"]["UserReclaimableLimit"], 58)
            icon_cfg = v4["Daemon"]["Override"]["com.apple.iconservices.iconservicesagent"]
            self.assertEqual(icon_cfg["InactiveHardMemoryLimit"], 256)
            self.assertEqual(icon_cfg["ActiveSoftMemoryLimit"], 1124)
            jpeg_cfg = v4["Daemon"]["Override"]["com.annibale.jpegd"]
            self.assertEqual(jpeg_cfg["ActiveSoftMemoryLimit"], 256)
            self.assertEqual(jpeg_cfg["InactiveHardMemoryLimit"], 256)
            self.assertEqual(jpeg_cfg["JetsamPriority"], 140)
            self.assertEqual(v4["Daemon"]["Override"]["com.apple.gamepolicyd"]["ActiveSoftMemoryLimit"], 48)
            self.assertEqual(v4["Daemon"]["Override"]["com.apple.gamepolicyd"]["InactiveHardMemoryLimit"], 32)
            self.assertEqual(v4["Daemon"]["Override"]["com.apple.CallHistorySyncHelper"]["ActiveSoftMemoryLimit"], 48)
            self.assertEqual(v4["Daemon"]["Override"]["com.apple.CallHistorySyncHelper"]["InactiveHardMemoryLimit"], 32)
            kb_cfg = v4["Extension"]["Override"]["com.apple.keyboard-service"]
            self.assertEqual(kb_cfg["ActiveHardMemoryLimit"], 512)
            self.assertEqual(kb_cfg["InactiveHardMemoryLimit"], 384)
            self.assertEqual(kb_cfg["ThreadLimit"], 64)
            self.assertEqual(kb_cfg["JetsamPriority"], 80)
            ntk_cfg = v4["XPCService"]["Override"]["com.apple.NTKFaceSnapshotService"]
            self.assertEqual(ntk_cfg["ActiveSoftMemoryLimit"], 256)
            self.assertEqual(ntk_cfg["InactiveHardMemoryLimit"], 192)

            mkjobs = ROOT / "hackios-xnu-userland/userland/mkjobs.py"
            mkcache = ROOT / "hackios-xnu-userland/userland/mkcache.py"
            subprocess.run(
                [sys.executable, str(mkjobs), "--rest", str(rootfs), str(dest)],
                check=True,
                env=dict(os.environ, ALLOW="com.apple.dmd audio bluetooth"),
                stdout=subprocess.DEVNULL,
            )
            names = {p.name for p in dest.iterdir()}
            for blocked in (
                "com.apple.lskdd.plist",
                "com.apple.lskdP7d.plist",
                "com.apple.fairplayd.H2.plist",
                "com.apple.fileindexerd.plist",
                "com.apple.sysdiagnose.darwinos.plist",
                "com.apple.corerepaird.darwinos.plist",
                "com.apple.sysmond.darwinos.plist",
                "com.apple.systemstatusd-nonui.plist",
            ):
                self.assertNotIn(blocked, names, blocked)
            for required in (
                "com.apple.jetsamproperties.V57.plist",
                "com.apple.sysdiagnose.plist",
                "com.apple.systemstatusd.plist",
                "com.apple.accessibility.heard.plist",
                "com.apple.cloudpaird.plist",
                "com.apple.fairplaydeviceidentityd.plist",
                "com.apple.CommCenter.plist",
                "com.apple.bluetoothd.plist",
            ):
                self.assertIn(required, names, required)

            out_cache = Path(td) / "launchd.plist"
            subprocess.run(
                [sys.executable, str(mkcache), str(rootfs / "System/Library/xpc/launchd.plist"),
                 str(dest), str(out_cache)],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            cache = plistlib.loads(out_cache.read_bytes())
            after = {"/LaunchDaemons/" + n: {"sha256": "ok"} for n in names}
            package_jetsam.verify_jetsam_properties_staged(after, cache, staged)
            self.assertIn("/System/Library/LaunchDaemons/com.apple.sysdiagnose.plist", cache["LaunchDaemons"])

    def test_build_sh_and_package_py_wiring(self):
        pkg_src = (ROOT / "tools/k90auto/package.py").read_text()
        self.assertLessEqual(len(pkg_src.splitlines()), 1200)
        self.assertIn("package_jetsam.stage_jetsam_properties", pkg_src)
        self.assertIn("package_jetsam.verify_jetsam_properties_staged", pkg_src)
        self.assertIn('"jetsam_properties": jetsam_staged', pkg_src)

        bsh_path = ROOT / "hackios-xnu-userland/userland/build.sh"
        bsh_src = bsh_path.read_text()
        jp_pos = bsh_src.find("com.apple.jetsamproperties.*.plist")
        mkcache_pos = bsh_src.find("./mkcache.py")
        self.assertGreater(jp_pos, 0)
        self.assertGreater(mkcache_pos, jp_pos)
        self.assertIn('install -m 0644 "$_jp" root/LaunchDaemons/', bsh_src)
        self.assertIn("com.apple.iconservices.iconservicesagent", bsh_src)
        self.assertIn("com.annibale.jpegd", bsh_src)
        subprocess.run(["bash", "-n", str(bsh_path)], check=True)


if __name__ == "__main__":
    unittest.main()
