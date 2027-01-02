#!/usr/bin/env python3
"""Make the K90 boot image out of a release, the user's IPSW and the user's phone (macOS or Linux).

usage: assemble.py ipsw DIR
           downloads os.dmg, systemos.dmg and appos.dmg of the release's iOS build from Apple
           into DIR and decrypts them (about 10.4 GB of downloads, 15 GB on disk)
       assemble.py wifi-mac --serial SERIAL -o FILE
           saves wlan0's permanent address from the phone running Android
       assemble.py sensors --serial SERIAL -o FILE
           saves the phone's /vendor/etc/sensors, /odm/etc/sensors and /mnt/vendor/persist/sensors
           config and factory calibration archive from Android (requires su)
       assemble.py build --ipsw DIR --modem IMG --bluetooth IMG --zap FILE [--iris FILE] [--camera DIR]
                         [--wifi-mac-file FILE] [--sensors FILE] [--header-version {1,3,4}] [-o DIR]
           makes DIR/root.apfs and DIR/boot-ios.img (default DIR: ./out)

Run it from the unpacked release (hackios-k90-vX.Y.Z/tools/release/assemble.py). --modem and
--bluetooth are images of the phone's modem_a and bluetooth_a partitions (.img or .img.gz),
--zap is the phone's /odm/firmware/gen80000_zap.mbn, --camera a directory with the phone's camera
sensor modules (/odm/lib64/camera/com.qti.sensormodule.annibale_*.bin) and colour tuning files
(com.qti.tuned.annibale_*.bin, in the same directory); docs/user-guide.md says
how to read them.

Needs Python 3.10 or newer and 7-Zip 23 or newer (7zz or 7z) on PATH; `ipsw` also needs the
Python package cryptography. The wifi-mac command uses adb to read wlan0 on stock Android.
"""
import argparse
import io
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zlib
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASE = HERE.parent.parent
sys.path.insert(0, str(HERE))
import localfiles  # noqa: E402
from localfiles import file_sha256 as digest  # noqa: E402

K = RELEASE / "hackios-xnu-kernel"
sys.path.insert(0, str(K / "xnuloader"))
U = RELEASE / "hackios-xnu-userland"
sys.path.insert(0, str(U / "tools/apfs"))
DMGS = ("os", "systemos", "appos")
# the firmware files each partition image gives (mk-fw-wifi.py / mk-fw-bt.py extract)
FIRMWARE_TOOLS = {"modem": "mk-fw-wifi.py", "bluetooth": "mk-fw-bt.py"}


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def say(text):
    print(f"assemble: {text}", flush=True)


def seven_zip():
    for name in ("7zz", "7z"):
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("7-Zip is not on PATH: install 7-Zip 23 or newer (brew install sevenzip, apt install 7zip)")


def load_release():
    manifest = json.loads((RELEASE / "manifest.json").read_text())
    files = manifest["files"]
    if "payload/kernel.bin" not in files:
        raise SystemExit("payload/kernel.bin: SHA-256 missing from manifest.json; unpack the release again")
    for rel, want in files.items():
        if rel == "manifest.json":
            continue
        path = RELEASE / rel
        if not path.is_file():
            raise SystemExit(f"{rel}: missing; unpack the release again")
        if digest(path) != want:
            raise SystemExit(f"{rel}: SHA-256 differs from manifest.json; unpack the release again")
    recipes = plistlib.loads((RELEASE / "local-files.plist").read_bytes())
    if recipes["format"] != localfiles.FORMAT:
        raise SystemExit("local-files.plist is of another format than this assemble.py")
    return manifest, recipes["files"]


def fetch_ipsw(target):
    manifest, _ = load_release()
    ipsw = manifest["ios"]["ipsw"]
    target.mkdir(parents=True, exist_ok=True)
    for name in DMGS:
        member = ipsw["members"][name]
        out = target / f"{name}.dmg"
        if out.is_file() and out.stat().st_size == manifest["ios"]["dmg_bytes"][name]:
            say(f"{out} is there")
            continue
        raw = target / member
        say(f"downloading {member} ({name}.dmg)")
        run([sys.executable, RELEASE / "tools/ipsw/fetch.py", member, raw, ipsw["url"], ipsw["zip_bytes"]])
        if member.endswith(".aea"):
            say(f"decrypting {raw.name}")
            run([sys.executable, RELEASE / "tools/ipsw/aea.py", raw, out])
            raw.unlink()
        else:
            raw.rename(out)
    kc_member = ipsw["members"].get("kernelcache")
    if kc_member:
        kc_out = target / "kernelcache.macho"
        kc_bytes = manifest["ios"].get("kernelcache_bytes")
        kc_sha = manifest["ios"].get("kernelcache_sha256", "")
        if kc_out.is_file() and (kc_bytes is None or kc_out.stat().st_size == kc_bytes):
            say(f"{kc_out} is there")
        else:
            raw = target / kc_member
            say(f"downloading {kc_member} (kernelcache.macho)")
            run([sys.executable, RELEASE / "tools/ipsw/fetch.py", kc_member, raw, ipsw["url"], ipsw["zip_bytes"]])
            cmd = [sys.executable, K / "tools/usb_inject.py", "extract-kc", raw, "-o", kc_out]
            if kc_sha:
                cmd.extend(["--expect-sha256", kc_sha])
            run(cmd)
            raw.unlink()
    say(f"{target}: {', '.join(f'{n}.dmg' for n in DMGS)} ready")


def extract_ios(seven, ipsw, refs, work):
    """The iOS files the recipes name, read out of the DMGs with 7-Zip: ref -> path."""
    found = {}
    for volume in DMGS:
        paths = sorted({ref.split(":", 1)[1] for ref in refs if ref.startswith(volume + ":")})
        if not paths:
            continue
        listing = work / f"{volume}.list"
        listing.write_text("".join(p + "\n" for p in paths))
        out = work / volume
        run([seven, "x", "-y", "-bso0", "-bsp0", ipsw / f"{volume}.dmg", f"-o{out}", f"@{listing}"])
        for p in paths:
            if not (out / p).is_file():
                raise SystemExit(f"{volume}.dmg has no {p}: is it the release's iOS build?")
            found[f"{volume}:{p}"] = out / p
    return found


def var_skeleton(seven, ipsw, work):
    listing = work / "var.slt"
    with open(listing, "w") as out:
        run([seven, "l", "-slt", ipsw / "os.dmg", "private/var/*"], stdout=out, stderr=subprocess.DEVNULL)
    return run([sys.executable, U / "ios26/full-system.py", "skeleton", listing], capture_output=True, text=True).stdout


def firmware(args, recipes, work):
    """name -> bytes of every firmware file the recipes ask for."""
    images = {"modem": args.modem, "bluetooth": args.bluetooth}
    files = {}
    for source, tool in FIRMWARE_TOOLS.items():
        out = work / f"fw-{source}"
        run([sys.executable, K / "tools" / tool, "extract", images[source], out], stdout=subprocess.DEVNULL)
        for r in recipes:
            if r["kind"] == "firmware" and r["source"] == source:
                path = out / r["name"]
                if not path.is_file():
                    raise SystemExit(f"{images[source]} has no {r['name']}: is it this phone's {source}_a partition?")
                files[r["name"]] = path.read_bytes()
    for r in recipes:
        if r["kind"] == "firmware" and r["source"] == "zap":
            files[r["name"]] = args.zap.read_bytes()
        if r["kind"] == "firmware" and r["source"] == "iris":
            if args.iris is None:
                raise SystemExit("this release requires --iris FILE (the phone's vpu35_4v.mbn)")
            files[r["name"]] = args.iris.read_bytes()
        if r["kind"] == "firmware" and r["source"] == "camera":
            module = (args.camera or Path()) / r["module"]
            if args.camera is None or not module.is_file():
                raise SystemExit(f"this release requires --camera DIR with the phone's {r['module']}")
            out = work / r["name"]
            run([sys.executable, K / "tools/camsensor.py", "--profile", module, r["mode"], out], stdout=subprocess.DEVNULL)
            files[r["name"]] = out.read_bytes()
        if r["kind"] == "firmware" and r["source"] == "camera-tuning":
            tuned, module = (args.camera or Path()) / r["tuned"], (args.camera or Path()) / r["module"]
            for f in (tuned, module):
                if args.camera is None or not f.is_file():
                    raise SystemExit(f"this release requires --camera DIR with the phone's {f.name}")
            out = work / r["name"]
            run([sys.executable, K / "tools/camtuning.py", tuned, out, module, r["mode"]], stdout=subprocess.DEVNULL)
            files[r["name"]] = out.read_bytes()
    return files


def _parse_permanent_wifi_mac(stdout):
    from wifi_mac import normalize_factory_mac

    line = stdout.decode("ascii").strip()
    prefix = "Permanent address: "
    if not line.startswith(prefix) or len(line.splitlines()) != 1:
        raise ValueError
    return normalize_factory_mac(line[len(prefix):])


def export_wifi_mac(serial, output):
    if not serial.strip():
        raise SystemExit("an Android device serial is required")
    commands = [
        ["adb", "-s", serial, "shell", "ethtool", "-P", "wlan0"],
        ["adb", "-s", serial, "shell", "su -c 'ethtool -P wlan0'"],
    ]
    address = None
    any_zero = False
    for command in commands:
        try:
            result = subprocess.run(command, capture_output=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise SystemExit("could not query the selected Android device with adb") from None
        if result.returncode:
            continue
        any_zero = True
        try:
            address = _parse_permanent_wifi_mac(result.stdout)
            break
        except ValueError:
            continue
    if address is None:
        if not any_zero:
            raise SystemExit("could not read the permanent wlan0 address from the selected Android device")
        raise SystemExit("Android did not return one valid permanent wlan0 address")

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, mode="w", encoding="ascii", delete=False) as f:
            temporary = Path(f.name)
            os.fchmod(f.fileno(), 0o600)
            f.write(address + "\n")
        os.replace(temporary, output)
    except OSError:
        raise SystemExit("could not save the factory address file") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    say("saved the permanent wlan0 address")


SENSORS_MAX_FILES = 4096
SENSORS_MAX_FILE_BYTES = 1 << 20
SENSORS_MAX_TOTAL_BYTES = 16 << 20
SENSORS_MAX_PATH_BYTES = 190
SENSORS_PREFIXES = ("vendor/etc/sensors/", "odm/etc/sensors/", "persist/sensors/")


def _normalize_sensor_rel(raw_name):
    rel = raw_name.strip().lstrip("./")
    while rel.endswith("/") and len(rel) > 1:
        rel = rel[:-1]
    if rel.startswith("mnt/vendor/persist/"):
        rel = rel[len("mnt/vendor/"):]
    parts = rel.split("/")
    if not rel or raw_name.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"invalid sensor archive path: {raw_name!r}")
    if len(rel.encode("utf-8")) > SENSORS_MAX_PATH_BYTES:
        raise ValueError(f"sensor archive path too long: {rel!r}")
    if rel in ("vendor", "vendor/etc", "vendor/etc/sensors",
               "odm", "odm/etc", "odm/etc/sensors",
               "persist", "persist/sensors"):
        return rel
    if not any(rel.startswith(p) for p in SENSORS_PREFIXES):
        raise ValueError(f"unexpected path in sensor archive: {rel!r}")
    return rel


def sanitize_sensors_tar(raw_bytes):
    """Validate and repack an Android sensor archive into a canonical USTAR archive."""
    files = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:*") as src:
            members = src.getmembers()
            if len(members) > SENSORS_MAX_FILES:
                raise ValueError("sensor archive exceeds 4096 entries")
            for member in members:
                if Path(member.name.rstrip("/")).name.startswith("._"):
                    continue
                rel = _normalize_sensor_rel(member.name)
                if member.isdir():
                    continue
                if not member.isfile():
                    raise ValueError(f"non-regular entry in sensor archive: {rel}")
                if member.size < 0 or member.size > SENSORS_MAX_FILE_BYTES:
                    raise ValueError(f"sensor file too large: {rel}")
                extracted = src.extractfile(member)
                data = extracted.read() if extracted is not None else b""
                if len(data) != member.size:
                    raise ValueError(f"truncated sensor file: {rel}")
                total += len(data)
                if total > SENSORS_MAX_TOTAL_BYTES:
                    raise ValueError("sensor archive exceeds 16 MiB unpacked")
                files[rel] = data
    except (tarfile.TarError, OSError, UnicodeError) as exc:
        raise ValueError(f"unreadable sensor archive: {exc}") from None
    return _emit_sensors_ustar(files)


def _emit_sensors_ustar(files):
    if "vendor/etc/sensors/sns_reg_config" not in files:
        raise ValueError("sensor archive lacks vendor/etc/sensors/sns_reg_config")
    if "odm/etc/sensors/config/json.lst" not in files:
        raise ValueError("sensor archive lacks odm/etc/sensors/config/json.lst")
    if not any(k.startswith("persist/sensors/registry/registry/") for k in files):
        raise ValueError("sensor archive lacks persist/sensors/registry/registry calibration entries")
    dirs = set()
    for rel in files:
        parts = rel.split("/")
        for idx in range(1, len(parts)):
            dirs.add("/".join(parts[:idx]))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as dst:
        for d in sorted(dirs):
            info = tarfile.TarInfo(d)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            dst.addfile(info)
        for rel in sorted(files):
            data = files[rel]
            info = tarfile.TarInfo(rel)
            info.type = tarfile.REGTYPE
            info.mode = 0o644
            info.size = len(data)
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            dst.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def read_sensors_input(path):
    if path is None:
        return None
    if path.is_dir():
        files = {}
        total = 0
        count = 0
        for root_rel, mapped in (("vendor/etc/sensors", "vendor/etc/sensors"),
                                 ("odm/etc/sensors", "odm/etc/sensors"),
                                 ("mnt/vendor/persist/sensors", "persist/sensors"),
                                 ("persist/sensors", "persist/sensors")):
            base = path / root_rel
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                dirnames.sort()
                for fname in sorted(filenames):
                    if fname.startswith("._"):
                        continue
                    count += 1
                    if count > SENSORS_MAX_FILES:
                        raise SystemExit("--sensors directory exceeds 4096 files")
                    fpath = Path(dirpath) / fname
                    st = fpath.lstat()
                    if not stat.S_ISREG(st.st_mode):
                        raise SystemExit(f"--sensors contains non-regular file: {fpath.name}")
                    if st.st_size > SENSORS_MAX_FILE_BYTES:
                        raise SystemExit(f"--sensors file exceeds 1 MiB: {fpath.name}")
                    rel = f"{mapped}/{fpath.relative_to(base).as_posix()}"
                    _normalize_sensor_rel(rel)
                    data = fpath.read_bytes()
                    total += len(data)
                    if total > SENSORS_MAX_TOTAL_BYTES:
                        raise SystemExit("--sensors directory exceeds 16 MiB")
                    files[rel] = data
        try:
            return _emit_sensors_ustar(files)
        except ValueError as exc:
            raise SystemExit(f"invalid --sensors directory: {exc}") from None
    if not path.is_file():
        raise SystemExit(f"{path}: not found")
    if path.stat().st_size > SENSORS_MAX_TOTAL_BYTES + (2 << 20):
        raise SystemExit("--sensors archive exceeds size limit")
    try:
        return sanitize_sensors_tar(path.read_bytes())
    except ValueError as exc:
        raise SystemExit(f"invalid --sensors archive: {exc}") from None


def export_sensors(serial, output):
    if not serial.strip():
        raise SystemExit("an Android device serial is required")
    command = [
        "adb", "-s", serial, "shell",
        "su -c 'tar -cf - -C / vendor/etc/sensors odm/etc/sensors mnt/vendor/persist/sensors'",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("could not query the selected Android device with adb") from None
    if result.returncode != 0 or not result.stdout:
        raise SystemExit("could not read sensor configuration and calibration from Android (requires su)")
    try:
        clean_tar = sanitize_sensors_tar(result.stdout)
    except ValueError as exc:
        raise SystemExit(f"Android did not return a valid sensor archive: {exc}") from None

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as f:
            temporary = Path(f.name)
            os.fchmod(f.fileno(), 0o600)
            f.write(clean_tar)
        os.replace(temporary, output)
    except OSError:
        raise SystemExit("could not save the sensor archive file") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    say(f"saved the phone's sensor configuration and factory calibration ({len(clean_tar)} bytes)")


def seal_boot(root_image, payload, image, wifi_mac_file=None, kernel_path=None, header_version=1,
              private_output=False):
    kernel = RELEASE / "payload/kernel.bin" if kernel_path is None else kernel_path
    command = [sys.executable, K / "xnuloader/mkstandalone.py", "--kernel", kernel,
               "--ramdisk", root_image, "--boot-image", RELEASE / "payload/flashboot.apfs", "-o", payload, "--no-lz4"]
    if wifi_mac_file is not None:
        command.extend(["--wifi-mac-file", wifi_mac_file])
    run(command, stdout=subprocess.DEVNULL)
    shell, _ = localfiles.BOOT_HEADERS[header_version]
    reseal = [sys.executable, K / "tools/reseal-loader-img.py", RELEASE / "payload" / shell,
              payload, "--header-version", str(header_version), "-o"]
    if wifi_mac_file is None and not private_output:
        run([*reseal, image], stdout=subprocess.DEVNULL)
        return
    with tempfile.TemporaryDirectory(dir=image.parent) as private:
        staged = Path(private) / image.name
        run([*reseal, staged], stdout=subprocess.DEVNULL, umask=0o077)
        staged.chmod(0o600)
        os.replace(staged, image)


def check_wifi_mac_input(manifest, path):
    if manifest.get("requires_factory_wifi_mac", False):
        if path is None:
            raise SystemExit("this release requires --wifi-mac-file FILE from the phone's Android installation")
        from wifi_mac import read_factory_mac

        try:
            read_factory_mac(path)
        except ValueError:
            raise SystemExit("cannot read a single valid factory address from --wifi-mac-file") from None
    elif path is not None:
        raise SystemExit("this release predates factory Wi-Fi address import")


def verify_root_image(image, volume, entries):
    """Check the metadata the APFS writer actually stored, independently of firmware and zlib."""
    import apfs

    def describe(kind, value):
        return f"link -> {value!r}" if kind == "link" else f"{kind} {value:04o}"

    # localfiles.tree normalizes link permissions across hosts. Compare the target for links.
    expected = {rel: (kind, target if kind == "link" else mode) for rel, kind, mode, target in entries}
    expected[""] = ("dir", 0o755)
    kinds = {stat.S_IFDIR: "dir", stat.S_IFREG: "file", stat.S_IFLNK: "link"}

    def check(rel, inode):
        want = expected.pop(rel, None)
        if inode is None:
            raise SystemExit(f"{image}: /{rel}: missing inode")
        kind = kinds.get(stat.S_IFMT(inode.mode), "unknown")
        value = stat.S_IMODE(inode.mode)
        if kind == "link":
            target = inode.symlink_target_bytes()
            value = os.fsdecode(target) if target is not None else None
        if (kind, value) != want:
            wanted = describe(*want) if want else "absent"
            raise SystemExit(f"{image}: /{rel}: expected {wanted}, got {describe(kind, value)}")

    try:
        with closing(apfs.Container(str(image))) as container:
            vol = apfs.pick_volume(container, volume)
            check("", vol.inode(apfs.ROOT_DIR_INO_NUM))
            for path, _, fid, _ in apfs.walk(vol, apfs.ROOT_DIR_INO_NUM):
                check(path[1:], vol.inode(fid))
    except apfs.ApfsError as error:
        raise SystemExit(f"{image}: cannot verify APFS metadata: {error}") from None
    if expected:
        rel = next(iter(expected))
        raise SystemExit(f"{image}: /{rel}: expected {describe(*expected[rel])}, got missing entry")


def build(args):
    manifest, recipes = load_release()
    check_wifi_mac_input(manifest, args.wifi_mac_file)
    sensors_tar = read_sensors_input(getattr(args, "sensors", None))
    shell, boot_key = localfiles.BOOT_HEADERS[args.header_version]
    if boot_key not in manifest["expected"] or f"payload/{shell}" not in manifest["files"]:
        raise SystemExit(f"release has no verified v{args.header_version} loader")
    seven = seven_zip()
    for name in DMGS:
        dmg = args.ipsw / f"{name}.dmg"
        want = manifest["ios"]["dmg_bytes"][name]
        if not dmg.is_file() or dmg.stat().st_size != want:
            raise SystemExit(f"{dmg}: missing or not {want} bytes; run `assemble.py ipsw {args.ipsw}` first")
    for path in (args.modem, args.bluetooth, args.zap, *([args.iris] if args.iris else [])):
        if not path.is_file():
            raise SystemExit(f"{path}: not found")
    args.output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="assemble-") as tmp:
        work = Path(tmp)
        say("reading the iOS files the release needs out of the IPSW")
        ios = extract_ios(seven, args.ipsw, {r["from"] for r in recipes if "from" in r}, work)
        skeleton = var_skeleton(seven, args.ipsw, work)
        say("extracting the phone's firmware")
        fw = firmware(args, recipes, work)

        say("making the root image")
        staging = work / "root"
        staging.mkdir()
        # Keep the APFS volume root traversable regardless of host umask while leaving temp dirs private.
        staging.chmod(0o755)
        by_path = {r["path"]: r for r in recipes}
        entries = manifest["root"]["entries"]
        for rel, kind, mode, target in entries:
            dest = staging / rel
            if kind == "dir":
                dest.mkdir()
            elif kind == "link":
                os.symlink(target, dest)
            elif rel not in by_path:
                shutil.copyfile(RELEASE / "root" / rel, dest)
        jobs_dir = staging / "LaunchDaemons"
        patch = localfiles.binary_patcher(RELEASE)
        order = sorted(recipes, key=lambda r: r["kind"] == "cache")  # the cache reads every finished job
        for r in order:
            jobs = {p.name: p.read_bytes() for p in jobs_dir.glob("*.plist")} if r["kind"] == "cache" else {}
            data = localfiles.make(r, lambda ref: ios[ref].read_bytes(), skeleton, jobs,
                                   lambda name: fw[name], patch)
            (staging / r["path"]).write_bytes(data)
        for rel, kind, mode, _ in reversed(entries):
            if kind != "link":
                os.chmod(staging / rel, mode)
        tree_sha = localfiles.tree_digest(staging)
        root_image = args.output / "root.apfs"
        run([sys.executable, U / "tools/apfs/mkapfs.py", "-z", "--plain", "fw", "-o", root_image,
             f"{manifest['volume']}={staging}"], stdout=subprocess.DEVNULL)
        verify_root_image(root_image, manifest["volume"], entries)

        expected = manifest["expected"]
        same_fw = all(localfiles.sha256(fw[n]) == h for n, h in expected["firmware_sha256"].items())
        if same_fw and tree_sha != expected["tree_sha256"]:
            raise SystemExit("the firmware is the release's, but the root image's files differ from the release's")
        root_sha = digest(root_image)
        say(f"sealing the boot image with {shell} (v{args.header_version})")
        usb_bind = manifest.get("usb_bind")
        boot_kernel = None
        if usb_bind:
            kc_path = args.ipsw / "kernelcache.macho"
            kc_bytes = manifest["ios"].get("kernelcache_bytes")
            if not kc_path.is_file() or (kc_bytes is not None and kc_path.stat().st_size != kc_bytes):
                raise SystemExit(f"{kc_path}: missing or wrong size; run `assemble.py ipsw {args.ipsw}` first")
            boot_kernel = work / "kernel-usb.bin"
            say("injecting native USB components from local kernelcache")
            run([sys.executable, K / "tools/usb_inject.py", "inject",
                 "--kc", kc_path, "--bind", RELEASE / usb_bind,
                 "--kernel", RELEASE / "payload/kernel.bin", "-o", boot_kernel])
        seal_kw = {"kernel_path": boot_kernel, "header_version": args.header_version}
        payload = work / "payload.bin"
        boot = args.output / "boot-ios.img"
        generic_root_sha = root_sha

        def pack_personal_sensors():
            sensors_dest = staging / "fw/sensors.tar"
            sensors_dest.parent.mkdir(parents=True, exist_ok=True)
            sensors_dest.write_bytes(sensors_tar)
            os.chmod(sensors_dest, 0o600)
            personal_entries = list(entries)
            if not any(rel == "fw" for rel, _, _, _ in personal_entries):
                personal_entries.append(("fw", "dir", 0o755, ""))
            personal_entries.append(("fw/sensors.tar", "file", 0o600, ""))
            run([sys.executable, U / "tools/apfs/mkapfs.py", "-z", "--plain", "fw", "-o", root_image,
                 f"{manifest['volume']}={staging}"], stdout=subprocess.DEVNULL)
            verify_root_image(root_image, manifest["volume"], personal_entries)
            os.chmod(root_image, 0o600)
            return digest(root_image)

        if generic_root_sha == expected["root_sha256"]:
            reference = work / "reference.img"
            seal_boot(root_image, payload, reference, **seal_kw)
            if digest(reference) != expected[boot_key]:
                raise SystemExit("generic boot image SHA-256 differs from the release reference")
            if sensors_tar is None and args.wifi_mac_file is None:
                shutil.copyfile(reference, boot)
            else:
                if sensors_tar is not None:
                    root_sha = pack_personal_sensors()
                seal_boot(root_image, payload, boot, args.wifi_mac_file,
                          private_output=(sensors_tar is not None), **seal_kw)
        else:
            if sensors_tar is not None:
                root_sha = pack_personal_sensors()
            seal_boot(root_image, payload, boot, args.wifi_mac_file,
                      private_output=(sensors_tar is not None), **seal_kw)

    say(f"{root_image}: {root_image.stat().st_size} bytes, SHA-256 {root_sha}")
    say(f"{boot}: {boot.stat().st_size} bytes, SHA-256 {digest(boot)}")
    if not same_fw:
        changed = [n for n, h in expected["firmware_sha256"].items() if localfiles.sha256(fw[n]) != h]
        say(f"the phone's firmware differs from the tested version in {', '.join(changed)}")
    elif generic_root_sha != expected["root_sha256"]:
        say(f"the root tree matches the release; this Python's zlib is {zlib.ZLIB_RUNTIME_VERSION}, "
            f"the release used {expected['zlib']}")
    elif args.wifi_mac_file is None and sensors_tar is None:
        say("both images are byte for byte the release's")
    else:
        say("the root image and generic boot image match the release reference")
    if args.wifi_mac_file is not None:
        say("boot-ios.img includes the phone's factory Wi-Fi address")
    if sensors_tar is not None:
        say("boot-ios.img includes the phone's sensor configuration and factory calibration")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ipsw", help="download and decrypt the three iOS disk images")
    p.add_argument("dir", type=Path)
    p = sub.add_parser("wifi-mac", help="save wlan0's factory address from stock Android")
    p.add_argument("--serial", required=True, help="Android device serial for adb")
    p.add_argument("-o", "--output", type=Path, required=True, help="local address file, created with mode 0600")
    p = sub.add_parser("sensors", help="save sensor configs and factory calibration from stock Android")
    p.add_argument("--serial", required=True, help="Android device serial for adb")
    p.add_argument("-o", "--output", type=Path, required=True, help="local sensor archive, created with mode 0600")
    p = sub.add_parser("build", help="make root.apfs and boot-ios.img")
    p.add_argument("--header-version", type=int, choices=tuple(localfiles.BOOT_HEADERS), default=1,
                   help="match the loader shell tested on this phone (default: 1)")
    p.add_argument("--ipsw", type=Path, required=True)
    p.add_argument("--wifi-mac-file", type=Path, help="file containing the phone's factory Wi-Fi address")
    p.add_argument("--sensors", type=Path, help="archive or directory with the phone's Android sensor configs")
    p.add_argument("--modem", type=Path, required=True)
    p.add_argument("--bluetooth", type=Path, required=True)
    p.add_argument("--zap", type=Path, required=True)
    p.add_argument("--iris", type=Path, help="the phone's signed vpu35_4v.mbn, required by releases with Iris")
    p.add_argument("--camera", type=Path, help="directory with the phone's camera sensor modules and tuning "
                                                "files, required by releases with the camera")
    p.add_argument("-o", "--output", type=Path, default=Path("out"))
    args = ap.parse_args()
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10 or newer is needed")
    if args.command == "ipsw":
        fetch_ipsw(args.dir)
    elif args.command == "wifi-mac":
        export_wifi_mac(args.serial, args.output)
    elif args.command == "sensors":
        export_sensors(args.serial, args.output)
    else:
        build(args)


if __name__ == "__main__":
    main()
