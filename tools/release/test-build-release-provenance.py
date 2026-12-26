#!/usr/bin/env python3
"""Verify ENG-19 third-party license, provenance and submodule commit checks in build-release.py."""
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("build_release", HERE / "build-release.py")
BR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BR)


class BuildReleaseProvenanceTest(unittest.TestCase):
    def test_licenses_exist_and_include_trollstore(self):
        self.assertIn("TrollStore.LICENSE", BR.LICENSES)
        self.assertIn("qualcomm-gpu-firmware.NOTICE.txt", BR.LICENSES)
        for name, path in BR.LICENSES.items():
            self.assertTrue(path.is_file(), f"missing license file for {name}: {path}")

    def test_sources_includes_trollstore(self):
        commits = BR.sources(allow_dirty=True)
        for repo in ("workspace", "hackios-xnu-kernel", "hackios-xnu-userland", "TrollStore"):
            self.assertIn(repo, commits)
            self.assertTrue(len(commits[repo]) >= 40, f"bad commit hash for {repo}: {commits[repo]}")

    def test_third_party_provenance_and_firmware_disjoint(self):
        self.assertTrue(set(BR.VENDOR_FIRMWARE).isdisjoint(BR.RELEASE_FIRMWARE))
        prov = BR.THIRD_PARTY_PROVENANCE
        for key in (
            "hackios-xnu-kernel/prebuilt/uefi/mkbootimg.py",
            "hackios-xnu-kernel/prebuilt/avb/avbtool.py",
            "TrollStore",
            "qualcomm-gpu-firmware",
            "apfs-tool",
            "sapd",
            "vendor-firmware-local-extract",
        ):
            self.assertIn(key, prov)
        self.assertEqual(set(prov["apfs-tool"]["files"]), set(BR.APFS_TOOLS))
        self.assertEqual(set(prov["vendor-firmware-local-extract"]["files"]), set(BR.VENDOR_FIRMWARE))
        for item in prov.values():
            for field in ("license_file", "notice_file"):
                if field in item:
                    fname = Path(item[field]).name
                    self.assertIn(fname, BR.LICENSES)

    def test_loader_version_reads_the_menu_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            efi = Path(tmp) / "loader-phone.efi"
            efi.write_bytes(b"MZ\0\0" + b"x" * 64 + b"XNULOADER-VERSION:v0.2.6\0" + b"\0" * 16)
            self.assertEqual(BR.loader_version(efi), "v0.2.6")
            efi.write_bytes(b"MZ" + b"XNULOADER-VERSION:af7b884730f8-dirty\0")
            self.assertEqual(BR.loader_version(efi), "af7b884730f8-dirty")
            efi.write_bytes(b"MZ" + b"build-id af7b884730f8dddd257ab4473203778f8537d3da\0")
            self.assertIsNone(BR.loader_version(efi))

    def test_app_pack_rejects_previous_source_and_mixed_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            packed = checkout / "packed"

            def fixture(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                return path

            app = fixture(packed / "root/lib/libannibale-app.dylib", b"previous dylib")
            config = fixture(packed / "root/etc/inject.conf",
                             b"/annibale/lib/libannibale-app.dylib systemstatusd\n")
            image = fixture(packed / "root.apfs", b"previous packed image fixture")
            input26 = fixture(packed / "root/bin/input26-service", b"previous input service")
            annsh = fixture(packed / "root/bin/annsh", b"command mailbox")
            package = fixture(checkout / "tools/k90auto/package.py", b"package source")
            video = fixture(checkout / "tools/k90auto/package_video.py", b"video plugin build")
            sources = {f"userland/src/inject/{name}": fixture(
                checkout / "hackios-xnu-userland/userland/src/inject" / name, name.encode())
                for name in ("inject_app.c", "inject_app_network.inc")}
            for name in ("input26_service.c", "input26_service.entitlements"):
                rel = f"userland/src/services/{name}"
                sources[rel] = fixture(checkout / "hackios-xnu-userland" / rel, name.encode())
            annsh_src = "userland/src/apps/annsh.c"
            sources[annsh_src] = fixture(checkout / "hackios-xnu-userland" / annsh_src, b"command mailbox source")
            builder = "userland/compile_targets.py"
            sources[builder] = fixture(checkout / "hackios-xnu-userland" / builder, b"input service target")
            manifest = packed / "manifest.json"

            def record():
                manifest.write_text(json.dumps({
                    "root_sha256": BR.digest(image),
                    "app_dylib_sha256": BR.digest(app),
                    "input26_sha256": BR.digest(input26),
                    "annsh_sha256": BR.digest(annsh),
                    "inject_conf_sha256": BR.digest(config),
                    "package_script_sha256": BR.digest(package),
                    "package_video_sha256": BR.digest(video),
                    "sources": {name: BR.digest(path) for name, path in sources.items()},
                }))

            record()
            BR.verify_app_pack(packed, checkout)
            app_net = sources["userland/src/inject/inject_app_network.inc"]
            app_net.write_bytes(b"current network hook source")
            # Old root and root image still agree; the previous release root check accepts it.
            BR.verify_release_root(packed / "root")
            with self.assertRaisesRegex(SystemExit, "inject_app_network.inc"):
                BR.verify_app_pack(packed, checkout)

            app.write_bytes(b"current dylib")
            image.write_bytes(b"current packed image fixture")
            record()
            BR.verify_app_pack(packed, checkout)
            for path in (app, config, image, package, video, input26, annsh, sources[annsh_src],
                         sources[builder], sources["userland/src/services/input26_service.c"],
                         sources["userland/src/services/input26_service.entitlements"]):
                with self.subTest(path=path.name):
                    original = path.read_bytes()
                    path.write_bytes(b"stale input")
                    with self.assertRaisesRegex(SystemExit, "differs from the app pack record"):
                        BR.verify_app_pack(packed, checkout)
                    path.write_bytes(original)
            valid = json.loads(manifest.read_text())
            for broken, message in (
                ("{", "unreadable pack manifest"),
                ("null", "invalid app pack manifest"),
                (json.dumps({**valid, "openh264_archive_sha256": "a" * 64}), "experimental OpenH264 pack"),
                (json.dumps({**valid, "sources": []}), "invalid app pack manifest"),
                (json.dumps({**valid, "root_sha256": 123}), "invalid SHA-256 for root_sha256"),
                (json.dumps({**valid, "sources": {}}), "invalid SHA-256 for userland/src/inject/inject_app.c"),
            ):
                with self.subTest(broken=message):
                    manifest.write_text(broken)
                    with self.assertRaisesRegex(SystemExit, message):
                        BR.verify_app_pack(packed, checkout)
            manifest.unlink()
            with self.assertRaisesRegex(SystemExit, "unreadable pack manifest"):
                BR.verify_app_pack(packed, checkout)

    def test_app_pack_binds_mescal_and_sapd_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            packed = checkout / "packed"

            def fixture(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                return path

            app = fixture(packed / "root/lib/libannibale-app.dylib", b"app")
            mescal = fixture(packed / "root/lib/libannibale-mescal.dylib", b"mescal")
            sapd_sha = "a" * 64
            config = fixture(packed / "root/etc/inject.conf", b"inject")
            image = fixture(packed / "root.apfs", b"root")
            input26 = fixture(packed / "root/bin/input26-service", b"input26")
            annsh = fixture(packed / "root/bin/annsh", b"annsh")
            package = fixture(checkout / "tools/k90auto/package.py", b"package")
            video = fixture(checkout / "tools/k90auto/package_video.py", b"video")
            rels = ("userland/src/inject/inject_app.c", "userland/src/inject/inject_app_network.inc",
                    "userland/compile_targets.py", "userland/src/apps/annsh.c",
                    "userland/src/services/input26_service.c", "userland/src/services/input26_service.entitlements",
                    "userland/src/inject/inject_mescal.m", "userland/src/inject/mescal_patch.c",
                    "userland/src/inject/mescal_patch.h", "userland/src/inject/mescal_sapd.c",
                    "userland/src/inject/mescal_sapd.h", "userland/src/sapd/main.go",
                    "userland/src/sapd/build.sh", "userland/src/sapd/sapd.entitlements")
            sources = {rel: fixture(checkout / "hackios-xnu-userland" / rel, rel.encode()) for rel in rels}
            manifest = packed / "manifest.json"
            manifest.write_text(json.dumps({
                "mescal": True,
                "root_sha256": BR.digest(image),
                "app_dylib_sha256": BR.digest(app),
                "mescal_dylib_sha256": BR.digest(mescal),
                "sapd_sha256": sapd_sha,
                "input26_sha256": BR.digest(input26),
                "annsh_sha256": BR.digest(annsh),
                "inject_conf_sha256": BR.digest(config),
                "package_script_sha256": BR.digest(package),
                "package_video_sha256": BR.digest(video),
                "sources": {name: BR.digest(path) for name, path in sources.items()},
            }))
            BR.verify_app_pack(packed, checkout)
            sources["userland/src/sapd/main.go"].write_bytes(b"changed")
            with self.assertRaisesRegex(SystemExit, "main.go"):
                BR.verify_app_pack(packed, checkout)

    def test_app_pack_binds_bundled_control_ipa_and_settingsd(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            packed = checkout / "packed"

            def fixture(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                return path

            app = fixture(packed / "root/lib/libannibale-app.dylib", b"app")
            config = fixture(packed / "root/etc/inject.conf", b"inject")
            image = fixture(packed / "root.apfs", b"root")
            input26 = fixture(packed / "root/bin/input26-service", b"input26")
            annsh = fixture(packed / "root/bin/annsh", b"annsh")
            settingsd = fixture(packed / "root/bin/annibale-settingsd", b"settingsd")
            control_ipa = fixture(packed / "root/share/AnnibaleControl.ipa", b"PK\x03\x04ipa")
            package = fixture(checkout / "tools/k90auto/package.py", b"package")
            video = fixture(checkout / "tools/k90auto/package_video.py", b"video")
            rels = ("userland/src/inject/inject_app.c", "userland/src/inject/inject_app_network.inc",
                    "userland/compile_targets.py", "userland/src/apps/annsh.c",
                    "userland/src/services/input26_service.c", "userland/src/services/input26_service.entitlements")
            sources = {rel: fixture(checkout / "hackios-xnu-userland" / rel, rel.encode()) for rel in rels}
            manifest = packed / "manifest.json"
            manifest.write_text(json.dumps({
                "root_sha256": BR.digest(image),
                "app_dylib_sha256": BR.digest(app),
                "input26_sha256": BR.digest(input26),
                "annsh_sha256": BR.digest(annsh),
                "settingsd_sha256": BR.digest(settingsd),
                "control_ipa_sha256": BR.digest(control_ipa),
                "inject_conf_sha256": BR.digest(config),
                "package_script_sha256": BR.digest(package),
                "package_video_sha256": BR.digest(video),
                "sources": {name: BR.digest(path) for name, path in sources.items()},
            }))
            BR.verify_app_pack(packed, checkout)
            control_ipa.write_bytes(b"stale ipa")
            with self.assertRaisesRegex(SystemExit, "AnnibaleControl.ipa"):
                BR.verify_app_pack(packed, checkout)

    def test_verify_release_root_strips_ax_and_keeps_statusbar(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib").mkdir()
            (root / "etc").mkdir()
            (root / "lib/libannibale-statusbar.dylib").write_bytes(b"sb")
            (root / "etc/inject.conf").write_text("/annibale/lib/libannibale-statusbar.dylib SpringBoard\n")
            BR.verify_release_root(root)

            (root / "lib/libannibale-ax.dylib").write_bytes(b"ax")
            with self.assertRaises(SystemExit):
                BR.verify_release_root(root)
            (root / "lib/libannibale-ax.dylib").unlink()

            (root / "etc/inject.conf").write_text("/annibale/lib/libannibale-ax.dylib SpringBoard\n")
            with self.assertRaises(SystemExit):
                BR.verify_release_root(root)

            (root / "etc/inject.conf").write_text("/annibale/lib/libannibale-statusbar.dylib " + ("A" * 4096) + "\n")
            with self.assertRaises(SystemExit):
                BR.verify_release_root(root)

    def test_boot_defaults_header_bundled_for_mkstandalone(self):
        # assemble.py runs mkstandalone.py from the release tree, which reads this header there
        spec = importlib.util.spec_from_file_location("mkstandalone", BR.K / "xnuloader/mkstandalone.py")
        mk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mk)
        header = mk.BOOT_DEFAULTS_HEADER.relative_to(BR.REPO.resolve()).as_posix()
        self.assertIn(header, BR.BUNDLED_TOOLS)
        for rel in BR.BUNDLED_TOOLS:
            self.assertTrue((BR.REPO / rel).exists(), f"bundled file missing: {rel}")

    def test_patched_programs_have_bundled_tools_and_are_refused_in_bundle_root(self):
        self.assertEqual({kind for kind, _ in BR.PATCHED_BINARIES.values()}, set(BR.localfiles.PATCHERS))
        for script, _ in BR.localfiles.PATCHERS.values():
            self.assertIn(script, BR.BUNDLED_TOOLS)
        for rel, (kind, _) in BR.PATCHED_BINARIES.items():
            with tempfile.TemporaryDirectory() as tmp:
                program = Path(tmp) / "root" / rel
                program.parent.mkdir(parents=True)
                program.write_bytes(b"apple-binary")
                with self.assertRaisesRegex(SystemExit, f"{kind} recipe"):
                    BR.private(Path(tmp))

    def test_changed_ios_program_is_refused_by_its_uuid(self):
        def program(uuid, body):
            commands = struct.pack("<4I", 0x32, 16, 0, 0) + struct.pack("<2I", 0x1B, 24) + uuid
            return struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 2, 2, 2, len(commands), 0, 0) + commands + body

        with tempfile.TemporaryDirectory() as tmp:
            ios, root = Path(tmp) / "ios", Path(tmp) / "root"
            (ios / "usr/sbin").mkdir(parents=True)
            root.mkdir()
            (ios / "usr/sbin/stock").write_bytes(program(b"A" * 16, b"original"))
            (ios / "usr/sbin/list").write_bytes(b"text")
            own, changed = root / "own", root / "changed"
            own.write_bytes(program(b"B" * 16, b"own"))
            changed.write_bytes(program(b"A" * 16, b"patched and signed again"))
            with mock.patch.object(BR, "IOS_VOLUMES", {"os": ios}):
                BR.refuse_apple_programs({"bin/own": own})
                with self.assertRaisesRegex(SystemExit, "bin/changed: iOS's os:usr/sbin/stock"):
                    BR.refuse_apple_programs({"bin/own": own, "bin/changed": changed})


if __name__ == "__main__":
    unittest.main()
