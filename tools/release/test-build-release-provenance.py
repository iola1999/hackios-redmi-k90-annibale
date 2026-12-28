#!/usr/bin/env python3
"""Verify ENG-19 third-party license, provenance and submodule commit checks in build-release.py."""
import importlib.util
import json
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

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
            # An older pack is no longer sufficient once the checkout ships K90 Control.
            control_main = fixture(checkout / "hackios-xnu-userland/userland/src/apps/control_app_main.m", b"app")
            with self.assertRaisesRegex(SystemExit, "package_control_sha256"):
                BR.verify_app_pack(packed, checkout)
            control_main.unlink()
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
            importer = fixture(packed / "root/bin/annibale-bootstrap", b"importer")
            tweaks = fixture(packed / "root/lib/libannibale-tweaks.dylib", b"tweaks")
            jpegd = fixture(packed / "root/bin/annibale-jpegd", b"jpegd")
            audio = fixture(packed / "root/lib/AnnibaleAudio.driver/AnnibaleAudio", b"audio")
            media = fixture(packed / "root/lib/libannibale-media.dylib", b"camera and ISP")
            vt = fixture(packed / "root/lib/libannibale-vt.dylib", b"VideoToolbox")
            control_ipa = packed / "root/share/AnnibaleControl.ipa"
            control_ipa.parent.mkdir()
            h264h7 = fixture(packed / "root/lib/VideoEncoders/H264H7.videoencoder", b"h264h7")
            bkdm1 = fixture(packed / "root/lib/libBKDM1.dylib", b"bkdm1")
            jetsam = fixture(packed / "root/LaunchDaemons/com.apple.jetsamproperties.V57.plist", b"jetsam")
            package = fixture(checkout / "tools/k90auto/package.py", b"package")
            video = fixture(checkout / "tools/k90auto/package_video.py", b"video")
            control = fixture(checkout / "tools/k90auto/package_control.py", b"control package builder")
            jetsam_py = fixture(checkout / "tools/k90auto/package_jetsam.py", b"jetsam staging script")
            input26_extra = (
                "userland/src/services/input26_ext_hid.c",
                "userland/src/services/input26_ext_hid.h",
                "userland/src/services/annibale_ext_hid.h",
                "userland/src/services/annibale_ext_hid_ios.h",
                "userland/src/services/input26_pedometer.inc",
            )
            audio_inputs = (
                "userland/src/services/audio_plugin.c",
                "userland/src/services/audio_plugin_actuator.inc",
                "userland/src/services/audio_plugin_controls.inc",
            )
            rels = ("userland/src/inject/inject_app.c", "userland/src/inject/inject_app_network.inc",
                    "userland/compile_targets.py", "userland/src/apps/annsh.c",
                    "userland/src/services/input26_service.c", "userland/src/services/input26_service.entitlements",
                    *input26_extra, *audio_inputs,
                    *BR.package_control.SOURCES, *BR.package_video.MEDIA_INPUTS,
                    *BR.package_video.CODEC_INPUTS, *BR.package_video.JPEGD_INPUTS,
                    "userland/src/services/bkdm1_mesa.m", "userland/src/apps/fptool.c")
            sources = {rel: fixture(checkout / "hackios-xnu-userland" / rel, rel.encode()) for rel in rels}
            iris = BR.package_video.IRIS_HEADER
            sources[iris] = fixture(checkout / "hackios-xnu-kernel" / iris, b"Iris ABI")
            jpeg_k_hdr = BR.package_video.JPEG_KERNEL_HEADER
            sources[jpeg_k_hdr] = fixture(
                checkout / "hackios-xnu-kernel" / jpeg_k_hdr,
                sources[BR.package_video.JPEG_USER_HEADER].read_bytes(),
            )

            def write_ipa(omit=None, stale=None):
                with zipfile.ZipFile(control_ipa, "w") as archive:
                    for name in ("packages.json", "irisin.json", "NOTICE.txt"):
                        if name != omit:
                            data = sources["userland/src/bootstrap/" + name].read_bytes()
                            archive.writestr("Payload/AnnibaleControl.app/" + name, b"old" if name == stale else data)

            write_ipa()
            manifest = packed / "manifest.json"
            base_doc = {
                "root_sha256": BR.digest(image),
                "app_dylib_sha256": BR.digest(app),
                "input26_sha256": BR.digest(input26),
                "annsh_sha256": BR.digest(annsh),
                "settingsd_sha256": BR.digest(settingsd),
                "package_control_sha256": BR.digest(control),
                "package_jetsam_sha256": BR.digest(jetsam_py),
                "bootstrap_sha256": BR.digest(importer),
                "tweaks_dylib_sha256": BR.digest(tweaks),
                "jpegd_sha256": BR.digest(jpegd),
                "media_dylib_sha256": BR.digest(media),
                "vt_dylib_sha256": BR.digest(vt),
                "h264h7_sha256": BR.digest(h264h7),
                "control_ipa_sha256": BR.digest(control_ipa),
                "jetsam_properties": [jetsam.name],
                "inject_conf_sha256": BR.digest(config),
                "package_script_sha256": BR.digest(package),
                "package_video_sha256": BR.digest(video),
                "sources": {name: BR.digest(path) for name, path in sources.items()},
            }
            manifest.write_text(json.dumps(base_doc))
            BR.verify_app_pack(packed, checkout)

            # Stale artifacts or sources for Wave 3/5 components must fail verification.
            for target_path, pattern in (
                (control, "package_control.py"),
                (jetsam_py, "package_jetsam.py"),
                (settingsd, "annibale-settingsd"),
                (control_ipa, "AnnibaleControl.ipa"),
                (importer, "annibale-bootstrap"),
                (tweaks, "libannibale-tweaks.dylib"),
                (jpegd, "annibale-jpegd"),
                (media, "libannibale-media.dylib"),
                (vt, "libannibale-vt.dylib"),
                (h264h7, "H264H7.videoencoder"),
                (sources[iris], "annibale_iris.h"),
                (sources[jpeg_k_hdr], "annibale_jpeg.h"),
                (sources["userland/src/services/annibale_jpegd.c"], "annibale_jpegd.c"),
                (sources["userland/src/services/camera_preview_pool.h"], "camera_preview_pool.h"),
                (sources["userland/src/inject/annibale_tweak_filter.h"], "annibale_tweak_filter.h"),
                (sources["userland/src/apps/annibale_exec_inject.h"], "annibale_exec_inject.h"),
                (sources["userland/src/services/input26_ext_hid.c"], "input26_ext_hid.c"),
                (sources["userland/src/services/input26_pedometer.inc"], "input26_pedometer.inc"),
                (sources["userland/src/services/audio_plugin_controls.inc"], "audio_plugin_controls.inc"),
                (sources["userland/src/inject/videotoolbox_iris_codec.inc"], "videotoolbox_iris_codec.inc"),
                (sources["userland/src/inject/videotoolbox_replaykit.mm"], "videotoolbox_replaykit.mm"),
                (sources["userland/src/services/camera_isp_video.inc"], "camera_isp_video.inc"),
                (sources["userland/src/services/camera_device_worker.inc"], "camera_device_worker.inc"),
                (sources["userland/control_ipa.py"], "control_ipa.py"),
                (sources["userland/src/bootstrap/packages.json"], "packages.json"),
                (sources["userland/src/apps/control_app.plist"], "control_app.plist"),
                (sources["userland/src/apps/annibale_settings_catalog.inc"], "annibale_settings_catalog.inc"),
                (sources["userland/src/apps/control_app_download.inc"], "control_app_download.inc"),
                (sources["userland/src/inject/h264h7_plugin.c"], "h264h7_plugin.c"),
                (sources["userland/src/services/bkdm1_mesa.m"], "bkdm1_mesa.m"),
            ):
                orig = target_path.read_bytes()
                target_path.write_bytes(b"stale")
                with self.assertRaisesRegex(SystemExit, pattern):
                    BR.verify_app_pack(packed, checkout)
                target_path.write_bytes(orig)

            for omit in ("package_control_sha256", "package_jetsam_sha256", "settingsd_sha256", "control_ipa_sha256",
                         "bootstrap_sha256", "tweaks_dylib_sha256", "jpegd_sha256", "media_dylib_sha256",
                         "vt_dylib_sha256", "h264h7_sha256"):
                doc = dict(base_doc)
                doc.pop(omit)
                manifest.write_text(json.dumps(doc))
                with self.assertRaisesRegex(SystemExit, omit):
                    BR.verify_app_pack(packed, checkout)
            # Diverged kernel and userland annibale_jpeg.h must fail even if both hashes match manifest.
            orig_k_jpeg = sources[jpeg_k_hdr].read_bytes()
            sources[jpeg_k_hdr].write_bytes(orig_k_jpeg + b"\n/* diverged */\n")
            diverged_doc = dict(base_doc)
            diverged_doc["sources"] = dict(base_doc["sources"])
            diverged_doc["sources"][jpeg_k_hdr] = BR.digest(sources[jpeg_k_hdr])
            manifest.write_text(json.dumps(diverged_doc))
            with self.assertRaisesRegex(SystemExit, "kernel and userland annibale_jpeg.h differ"):
                BR.verify_app_pack(packed, checkout)
            sources[jpeg_k_hdr].write_bytes(orig_k_jpeg)
            manifest.write_text(json.dumps(base_doc))
            # A freshly hashed archive can still contain stale resources or omit the license.
            for name in ("packages.json", "NOTICE.txt"):
                for fault in ("omit", "stale"):
                    with self.subTest(name=name, fault=fault):
                        write_ipa(**{fault: name})
                        manifest.write_text(json.dumps({**base_doc, "control_ipa_sha256": BR.digest(control_ipa)}))
                        with self.assertRaisesRegex(SystemExit, name):
                            BR.verify_app_pack(packed, checkout)
            write_ipa()
            base_doc["control_ipa_sha256"] = BR.digest(control_ipa)
            manifest.write_text(json.dumps(base_doc))

            # Missing jetsamproperties plist listed in manifest must fail.
            jetsam.unlink()
            with self.assertRaisesRegex(SystemExit, "jetsamproperties.V57.plist"):
                BR.verify_app_pack(packed, checkout)
            self.assertTrue(h264h7.is_file() and bkdm1.is_file() and audio.is_file())

    def test_app_pack_verifies_flashboot_sapd_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            packed = checkout / "packed"

            def fixture(path, body):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                return path

            sapd_body = b"\xcf\xfa\xed\xfe" + b"sapd-fixture-bytes" * 4
            fb_dir = checkout / "fb"
            fixture(fb_dir / "bin/sapd", sapd_body)
            flashboot = checkout / "flashboot.apfs"
            subprocess.run(
                [sys.executable, str(BR.REPO / "hackios-xnu-userland/tools/apfs/mkapfs.py"),
                 "-o", str(flashboot), f"Boot={fb_dir}"],
                check=True, stdout=subprocess.DEVNULL,
            )

            app = fixture(packed / "root/lib/libannibale-app.dylib", b"app")
            mescal = fixture(packed / "root/lib/libannibale-mescal.dylib", b"mescal")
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
            doc = {
                "mescal": True,
                "root_sha256": BR.digest(image),
                "app_dylib_sha256": BR.digest(app),
                "mescal_dylib_sha256": BR.digest(mescal),
                "sapd_sha256": BR.localfiles.sha256(sapd_body),
                "input26_sha256": BR.digest(input26),
                "annsh_sha256": BR.digest(annsh),
                "inject_conf_sha256": BR.digest(config),
                "package_script_sha256": BR.digest(package),
                "package_video_sha256": BR.digest(video),
                "sources": {name: BR.digest(path) for name, path in sources.items()},
            }
            manifest.write_text(json.dumps(doc))
            BR.verify_app_pack(packed, checkout, flashboot=flashboot)

            doc["sapd_sha256"] = "b" * 64
            manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(SystemExit, "/bin/sapd differs"):
                BR.verify_app_pack(packed, checkout, flashboot=flashboot)

    def test_verify_release_root_checks_control_ipa_icons_test_video_and_private_zip(self):
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        good_info = plistlib.dumps({
            "CFBundleExecutable": "AnnibaleControl",
            "CFBundleIdentifier": "com.annibale.control",
            "CFBundleIcons": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"]}},
        })

        def write_ipa(path, members):
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for name, body in members.items():
                    zf.writestr(name, body)

        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            root = bundle / "root"
            root.mkdir()
            ipa = root / "share/AnnibaleControl.ipa"
            valid_members = {
                "Payload/AnnibaleControl.app/Info.plist": good_info,
                "Payload/AnnibaleControl.app/AnnibaleControl": b"bin",
                "Payload/AnnibaleControl.app/AppIcon60x60@2x.png": png,
                "Payload/AnnibaleControl.app/AppIcon60x60@3x.png": png,
            }
            write_ipa(ipa, valid_members)
            BR.verify_release_root(root)
            BR.private(bundle)

            # Missing @3x icon or CFBundleIcons must fail.
            bad_missing = dict(valid_members)
            del bad_missing["Payload/AnnibaleControl.app/AppIcon60x60@3x.png"]
            write_ipa(ipa, bad_missing)
            with self.assertRaisesRegex(SystemExit, "AppIcon60x60@3x.png"):
                BR.verify_release_root(root)

            bad_no_icons = dict(valid_members)
            bad_no_icons["Payload/AnnibaleControl.app/Info.plist"] = plistlib.dumps({"CFBundleExecutable": "AnnibaleControl"})
            write_ipa(ipa, bad_no_icons)
            with self.assertRaisesRegex(SystemExit, "CFBundleIcons"):
                BR.verify_release_root(root)

            # Compressed host home path inside an IPA member must be caught by private().
            leaked = dict(valid_members)
            leaked["Payload/AnnibaleControl.app/AnnibaleControl"] = str(Path.home()).encode() + b"/secret"
            write_ipa(ipa, leaked)
            with self.assertRaisesRegex(SystemExit, "home directory path"):
                BR.private(bundle)

            write_ipa(ipa, valid_members)
            (root / "share/av-test-4s.mp4").write_bytes(b"mp4")
            with self.assertRaisesRegex(SystemExit, "av-test-4s.mp4"):
                BR.verify_release_root(root)

    def test_usb_inject_gate_matches_ipsw_members(self):
        self.assertEqual(BR.IPSW_SOURCE["members"].get("kernelcache"), "kernelcache.release.v57")
        self.assertIn("hackios-xnu-kernel/tools/usb_inject.py", BR.BUNDLED_TOOLS)
        self.assertIn("hackios-xnu-kernel/tools/usb_macho.py", BR.BUNDLED_TOOLS)
        self.assertIn(BR.USB_BIND, BR.BUNDLED_TOOLS)
        bind = json.loads((BR.REPO / BR.USB_BIND).read_text())
        self.assertGreater(int(bind["kc_bytes"]), 0)
        self.assertRegex(str(bind["kc_sha256"]), r"^[0-9a-f]{64}$")

    def test_verify_kernel_uninjected_refuses_stamp_and_nonzero_usb_sections(self):
        def make_macho(ro_body, text_body):
            seg_size = 72 + 2 * 80
            body_off = 32 + seg_size
            ro_off = body_off
            text_off = ro_off + len(ro_body)
            sect_ro = struct.pack(
                "<16s16sQQIIIIIIII",
                b"__usb_ro", b"__TEXT", 0xFFFFFE0007004000, len(ro_body), ro_off, 14, 0, 0, 0, 0, 0, 0,
            )
            sect_text = struct.pack(
                "<16s16sQQIIIIIIII",
                b"__usb_text", b"__TEXT_EXEC", 0xFFFFFE0007020000, len(text_body), text_off, 14, 0, 0, 0, 0, 0, 0,
            )
            seg_cmd = struct.pack(
                "<II16sQQQQIIII",
                0x19, seg_size, b"__TEXT", 0xFFFFFE0007000000, len(ro_body) + len(text_body),
                ro_off, len(ro_body) + len(text_body), 5, 5, 2, 0,
            )
            hdr = struct.pack("<8I", 0xFEEDFACF, 0x0100000C, 0, 2, 1, seg_size, 0, 0)
            return hdr + seg_cmd + sect_ro + sect_text + ro_body + text_body

        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / "root").mkdir()
            (bundle / "payload").mkdir()
            kern = bundle / "payload/kernel.bin"

            kern.write_bytes(make_macho(b"\x00" * 64, b"\x00" * 64))
            BR.verify_kernel_uninjected(kern)
            BR.private(bundle)

            # Stamped kernel must be refused directly and by private().
            kern.write_bytes(make_macho(b"ANNBUSB1" + b"\x00" * 56, b"\x00" * 64))
            with self.assertRaisesRegex(SystemExit, "ANNBUSB1"):
                BR.verify_kernel_uninjected(kern)
            with self.assertRaisesRegex(SystemExit, "ANNBUSB1"):
                BR.private(bundle)

            # Non-zero reserved __usb_text must be refused even without ANNBUSB1 magic.
            kern.write_bytes(make_macho(b"\x00" * 64, b"\x1f\x20\x03\xd5" + b"\x00" * 60))
            with self.assertRaisesRegex(SystemExit, "__TEXT_EXEC,__usb_text"):
                BR.verify_kernel_uninjected(kern)
            with self.assertRaisesRegex(SystemExit, "__TEXT_EXEC,__usb_text"):
                BR.private(bundle)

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

    def test_root_image_reader_bundled_for_assemble(self):
        for module in ("apfs.py", "apfs_reader.py", "apfs_super.py"):
            self.assertIn(f"hackios-xnu-userland/tools/apfs/{module}", BR.BUNDLED_TOOLS)

    def test_boot_defaults_header_bundled_for_mkstandalone(self):
        # assemble.py runs mkstandalone.py from the release tree, which reads this header there
        spec = importlib.util.spec_from_file_location("mkstandalone", BR.K / "xnuloader/mkstandalone.py")
        mk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mk)
        header = mk.BOOT_DEFAULTS_HEADER.relative_to(BR.REPO.resolve()).as_posix()
        self.assertIn(header, BR.BUNDLED_TOOLS)
        self.assertIn("hackios-xnu-kernel/xnuloader/loader-phone.efi", BR.BUNDLED_TOOLS)
        for rel in BR.BUNDLED_TOOLS:
            # loader-phone.efi is a gitignored build product checked at release time by build-release.py main().
            if rel == "hackios-xnu-kernel/xnuloader/loader-phone.efi":
                continue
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
