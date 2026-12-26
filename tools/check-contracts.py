#!/usr/bin/env python3
"""Validate HackiOS cross-layer numeric and string contracts against docs/contracts/numbers.toml.

Checks four contract namespaces across hackios-xnu-kernel and hackios-xnu-userland:
  1. Sysctls: every SYSCTL_*(_kern_annibale, ...) and custom SYSCTL_*(_kern, ...) in
     hackios-xnu-kernel/xnu/files/, uniqueness, type parity, and settings-catalog references.
  2. Custom IOKit selectors: AnnibaleGPU (kernel + annibalemetal.m + annibaledrawable.m +
     annibale_drm.c + air_metal_texture.inc), IOMobileFramebuffer (+ notify types),
     AppleKeyStore, and AppleCredentialManager DRCS command IDs.
  3. Darwin notifyd channels: all com.annibale.* notifyd channel names across userland
     and kernel userland-driver, plus cross-component macro parity.
  4. NVRAM keys and the annibale-boot-args allowlist: parity across xnuloader,
     MiniAppleARMBacklight, and annibale_settings_catalog.inc.

Usage:
  python3 tools/check-contracts.py [--summary] [--git-head] [--toml PATH]
"""
import argparse
import collections
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TOML = ROOT / "docs/contracts/numbers.toml"

RE_SYSCTL_ANN = re.compile(
    r"\bSYSCTL_(INT|UINT|QUAD|STRING|PROC|OPAQUE|LONG|ULONG)\s*\(\s*_kern_annibale\s*,"
    r"\s*[^,]+\s*,\s*([A-Za-z0-9_]+)\s*,",
    re.DOTALL,
)
RE_SYSCTL_KERN = re.compile(
    r"\bSYSCTL_(INT|UINT|QUAD|STRING|PROC|OPAQUE|LONG|ULONG)\s*\(\s*_kern\s*,"
    r"\s*[^,]+\s*,\s*([A-Za-z0-9_]+)\s*,",
    re.DOTALL,
)
RE_ENUM_ASSIGN = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(0x[0-9a-fA-F]+|\d+)\b")
RE_DEFINE_INT = re.compile(r"^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+(0x[0-9a-fA-F]+|\d+)\b", re.MULTILINE)
RE_DEFINE_STR = re.compile(r'^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+"([^"]+)"', re.MULTILINE)
RE_NOTIFY_CALL = re.compile(
    r'\bnotify_(?:register_(?:dispatch|check|mach_port|file_descriptor|signal)|post|set_state|get_state)\s*\(\s*'
    r'(?:[^,;\n]*?\?\s*"(com\.annibale\.[A-Za-z0-9_.-]+)"\s*:\s*"(com\.annibale\.[A-Za-z0-9_.-]+)"'
    r'|"(com\.annibale\.[A-Za-z0-9_.-]+)")',
    re.DOTALL,
)
RE_NOTIFY_MACRO = re.compile(r'^\s*#define\s+[A-Z0-9_]*NOTIFY[A-Z0-9_]*\s+"(com\.annibale\.[A-Za-z0-9_.-]+)"', re.MULTILINE)
RE_IOWR_GPU = re.compile(r"_IOWR\s*\(\s*'d'\s*,\s*(0x[0-9a-fA-F]+|\d+)\s*,")


def strip_c_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


class RepoView:
    """Read files either from the live working tree or from committed git HEAD."""

    def __init__(self, repo: Path, use_git_head: bool = False):
        self.repo = repo
        self.use_git_head = use_git_head
        self._head_index: set[str] | None = None

    def _ensure_head_index(self) -> set[str]:
        if self._head_index is None:
            res = subprocess.run(
                ["git", "-C", str(self.repo), "ls-tree", "-r", "--name-only", "HEAD"],
                capture_output=True, text=True, check=True,
            )
            self._head_index = set(res.stdout.splitlines())
        return self._head_index

    def exists(self, rel: str) -> bool:
        if self.use_git_head:
            return rel in self._ensure_head_index()
        return (self.repo / rel).is_file()

    def read_text(self, rel: str) -> str:
        if self.use_git_head:
            res = subprocess.run(
                ["git", "-C", str(self.repo), "show", f"HEAD:{rel}"],
                capture_output=True, check=True,
            )
            return res.stdout.decode("utf-8", errors="replace")
        return (self.repo / rel).read_text(errors="replace")

    def list_files(self, subdirs: list[str]) -> list[str]:
        if self.use_git_head:
            res = subprocess.run(
                ["git", "-C", str(self.repo), "ls-tree", "-r", "--name-only", "HEAD", "--", *subdirs],
                capture_output=True, text=True, check=True,
            )
            return [p for p in res.stdout.splitlines() if p]
        if (self.repo / ".git").exists():
            res = subprocess.run(
                ["git", "-C", str(self.repo), "ls-files", "--cached", "--others", "--exclude-standard", *subdirs],
                capture_output=True, text=True, check=True,
            )
            return [p for p in res.stdout.splitlines() if p and (self.repo / p).is_file()]
        out = []
        for sub in subdirs:
            base = self.repo / sub
            if base.is_file():
                out.append(sub)
            elif base.is_dir():
                for p in sorted(base.rglob("*")):
                    if p.is_file():
                        out.append(str(p.relative_to(self.repo)))
        return out

    def read_many(self, rels: list[str]) -> dict[str, str]:
        if not self.use_git_head:
            return {r: (self.repo / r).read_text(errors="replace") for r in rels if (self.repo / r).is_file()}
        if not rels:
            return {}
        res = subprocess.run(
            ["git", "-C", str(self.repo), "cat-file", "--batch"],
            input="".join(f"HEAD:{r}\n" for r in rels).encode("utf-8"),
            capture_output=True, check=True,
        )
        buf = res.stdout
        pos = 0
        out: dict[str, str] = {}
        for rel in rels:
            nl = buf.index(b"\n", pos)
            parts = buf[pos:nl].decode("utf-8", errors="replace").split()
            pos = nl + 1
            if len(parts) < 3 or parts[1] == "missing":
                continue
            size = int(parts[2])
            out[rel] = buf[pos:pos + size].decode("utf-8", errors="replace")
            pos += size + 1
        return out


def parse_int(token: str) -> int:
    return int(token, 0)


def in_range(value: int, bounds: list[int] | None) -> bool:
    return bool(bounds) and len(bounds) == 2 and bounds[0] <= value <= bounds[1]


def scan_kernel_sysctls(kernel: RepoView):
    ann = collections.defaultdict(list)
    kern_custom = collections.defaultdict(list)
    rels = [r for r in kernel.list_files(["xnu/files"]) if Path(r).suffix in (".c", ".cpp", ".inc", ".h", ".m", ".mm")]
    for rel, text in kernel.read_many(rels).items():
        raw = strip_c_comments(text)
        for m in RE_SYSCTL_ANN.finditer(raw):
            ann[m.group(2)].append((m.group(1), rel))
        for m in RE_SYSCTL_KERN.finditer(raw):
            kern_custom[m.group(2)].append((m.group(1), rel))
    return ann, kern_custom


def scan_settings_catalog_sysctls(userland: RepoView) -> set[str]:
    rel = "userland/src/apps/annibale_settings_catalog.inc"
    if not userland.exists(rel):
        return set()
    raw = strip_c_comments(userland.read_text(rel))
    return set(re.findall(r'"kern\.annibale\.([a-z0-9_]+)"', raw))


def scan_enum_prefix(text: str, prefixes: tuple[str, ...]) -> dict[str, int]:
    raw = strip_c_comments(text)
    found = {}
    for name, val in RE_ENUM_ASSIGN.findall(raw):
        if name.startswith(prefixes):
            found[name] = parse_int(val)
    for name, val in RE_DEFINE_INT.findall(raw):
        if name.startswith(prefixes):
            found[name] = parse_int(val)
    return found


def scan_notifyd_channels(kernel: RepoView, userland: RepoView) -> dict[str, set[str]]:
    channels = collections.defaultdict(set)
    for view, subs in [(userland, ["userland/src"]), (kernel, ["tools/userland-driver"])]:
        rels = [r for r in view.list_files(subs) if Path(r).suffix in (".c", ".cpp", ".inc", ".h", ".m", ".mm")]
        for rel, text in view.read_many(rels).items():
            raw = strip_c_comments(text)
            loc = f"{view.repo.name}/{rel}"
            for m in RE_NOTIFY_CALL.finditer(raw):
                for grp in m.groups():
                    if grp:
                        channels[grp].add(loc)
            for m in RE_NOTIFY_MACRO.finditer(raw):
                channels[m.group(1)].add(loc)
    return channels


def scan_bootarg_allowlists(kernel: RepoView, userland: RepoView):
    loader_raw = strip_c_comments(kernel.read_text("xnuloader/loader_04b_nvram_bootargs.inc"))
    loader_keys = re.findall(r'\{\s*"([a-z0-9_]+)"\s*,', loader_raw)

    cat_raw = strip_c_comments(userland.read_text("userland/src/apps/annibale_settings_catalog.inc"))
    cat_keys = []
    for block in re.finditer(r"\[ANN_SET_[A-Z0-9_]+\]\s*=\s*\{(.*?)\n\t\},", cat_raw, re.DOTALL):
        body = block.group(1)
        if "ANN_DELIV_BOOT_ARG" in body:
            m = re.search(r'\.target_name\s*=\s*"([a-z0-9_]+)"', body)
            if m:
                cat_keys.append(m.group(1))
    return loader_keys, cat_keys


def check_selector_table(
    errors: list[str],
    table_name: str,
    reg_entries: dict[str, int],
    code_entries: dict[str, int],
    private_range: list[int] | None = None,
    subset_only: bool = False,
) -> None:
    by_val = collections.defaultdict(list)
    for name, val in reg_entries.items():
        if not isinstance(val, int) or isinstance(val, bool):
            errors.append(f"{table_name}.{name}: selector must be an integer, got {val!r}")
            continue
        by_val[val].append(name)
        if in_range(val, private_range):
            errors.append(
                f"{table_name}.{name}={hex(val)} falls inside reserved private range "
                f"[{hex(private_range[0])}, {hex(private_range[1])}]"
            )
    for val, names in sorted(by_val.items()):
        if len(names) > 1:
            errors.append(f"{table_name}: duplicate selector {hex(val)} assigned to {', '.join(names)}")

    for name, val in sorted(code_entries.items()):
        if name not in reg_entries:
            errors.append(f"{table_name}: code defines unregistered selector {name}={hex(val)}")
        elif reg_entries[name] != val:
            errors.append(
                f"{table_name}.{name}: registry has {hex(reg_entries[name])}, code has {hex(val)}"
            )
    if not subset_only:
        for name, val in sorted(reg_entries.items()):
            if name not in code_entries:
                errors.append(f"{table_name}: registry entry {name}={hex(val)} not found in code")


def validate_contracts(data: dict, root: Path, use_git_head: bool = False) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    kernel = RepoView(root / "hackios-xnu-kernel", use_git_head=use_git_head)
    userland = RepoView(root / "hackios-xnu-userland", use_git_head=use_git_head)
    policy = data.get("policy", {})

    # 1. Sysctls
    reg_ann = data.get("sysctls", {}).get("kern_annibale", {})
    reg_kern = data.get("sysctls", {}).get("kern_custom", {})
    code_ann, code_kern = scan_kernel_sysctls(kernel)

    for label, reg_map, code_map, prefix in [
        ("sysctls.kern_annibale", reg_ann, code_ann, "kern.annibale."),
        ("sysctls.kern_custom", reg_kern, code_kern, "kern."),
    ]:
        for name, defs in sorted(code_map.items()):
            if len(defs) > 1:
                locs = ", ".join(f"{t}@{f}" for t, f in defs)
                errors.append(f"{label}: duplicate definition of {prefix}{name} in kernel ({locs})")
            if name not in reg_map:
                errors.append(f"{label}: unregistered kernel sysctl {prefix}{name} ({defs[0][0]} @ {defs[0][1]})")
            else:
                want_type = reg_map[name].get("type") if isinstance(reg_map[name], dict) else reg_map[name]
                if want_type != defs[0][0]:
                    errors.append(
                        f"{label}.{name}: registry type {want_type!r} != kernel type {defs[0][0]!r} ({defs[0][1]})"
                    )
        for name in sorted(reg_map):
            if name not in code_map:
                errors.append(f"{label}: stale registry entry {prefix}{name} missing from kernel")

    cat_sysctls = scan_settings_catalog_sysctls(userland)
    for name in sorted(cat_sysctls):
        if name not in reg_ann:
            errors.append(f"annibale_settings_catalog.inc references unregistered kern.annibale.{name}")

    # 2. Custom IOKit selectors
    sels = data.get("iokit_selectors", {})

    # 2a. AnnibaleGPU (kernel + 4 userland/driver consumers)
    gpu_reg = sels.get("AnnibaleGPU", {})
    gpu_kernel = scan_enum_prefix(
        kernel.read_text("xnu/files/iokit/Kernel/AnnibaleGPU.cpp"),
        ("kDrmGem", "kMsm", "kAnnibale"),
    )
    check_selector_table(
        errors, "iokit_selectors.AnnibaleGPU", gpu_reg, gpu_kernel,
        private_range=policy.get("gpu_selector_private"),
    )

    metal_rel = "tools/userland-driver/annibalemetal.m"
    if kernel.exists(metal_rel):
        metal_sels = scan_enum_prefix(kernel.read_text(metal_rel), ("kDrmGem", "kMsm", "kAnnibale"))
        check_selector_table(
            errors, "iokit_selectors.AnnibaleGPU(annibalemetal.m)", gpu_reg, metal_sels, subset_only=True
        )

    drawable_rel = "tools/userland-driver/annibaledrawable.m"
    if kernel.exists(drawable_rel):
        d_defs = scan_enum_prefix(kernel.read_text(drawable_rel), ("ANN_REQUEST_",))
        if "ANN_REQUEST_SURFACE" in d_defs and d_defs["ANN_REQUEST_SURFACE"] != gpu_reg.get("kAnnibaleSurface"):
            errors.append(
                f"annibaledrawable.m ANN_REQUEST_SURFACE={hex(d_defs['ANN_REQUEST_SURFACE'])} "
                f"!= AnnibaleGPU.kAnnibaleSurface={hex(gpu_reg.get('kAnnibaleSurface', -1))}"
            )

    drm_rel = "tools/mesa/annibale-drm/annibale_drm.c"
    if userland.exists(drm_rel):
        drm_defs = scan_enum_prefix(userland.read_text(drm_rel), ("ANNIBALE_GPU_", "GPU_REQUEST_"))
        for macro, reg_key in [("ANNIBALE_GPU_SURFACE", "kAnnibaleSurface"), ("GPU_REQUEST_MEMORY", "kAnnibaleMemory")]:
            if macro not in drm_defs:
                errors.append(f"annibale_drm.c missing expected macro {macro}")
            elif drm_defs[macro] != gpu_reg.get(reg_key):
                errors.append(
                    f"annibale_drm.c {macro}={hex(drm_defs[macro])} != AnnibaleGPU.{reg_key}={hex(gpu_reg.get(reg_key, -1))}"
                )

    air_tex_rel = "tools/mesa/air/air_metal_texture.inc"
    if userland.exists(air_tex_rel):
        iowr_vals = {parse_int(v) for v in RE_IOWR_GPU.findall(strip_c_comments(userland.read_text(air_tex_rel)))}
        if gpu_reg.get("kAnnibaleMemory") not in iowr_vals:
            errors.append(
                f"air_metal_texture.inc missing _IOWR('d', {hex(gpu_reg.get('kAnnibaleMemory', -1))}, ...) for kAnnibaleMemory"
            )

    # 2b. IOMobileFramebuffer methods + notify types
    fb_text = kernel.read_text("xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp")
    fb_methods = scan_enum_prefix(fb_text, ("kFBMethod",))
    check_selector_table(
        errors, "iokit_selectors.IOMobileFramebuffer", sels.get("IOMobileFramebuffer", {}), fb_methods,
        private_range=policy.get("fb_selector_private"),
    )
    fb_notifies = {
        k: v for k, v in scan_enum_prefix(fb_text, ("kFBNotify",)).items() if k != "kFBNotifyTypes"
    }
    check_selector_table(
        errors, "iokit_selectors.IOMobileFramebufferNotify", sels.get("IOMobileFramebufferNotify", {}), fb_notifies,
    )

    # 2c. AppleKeyStore
    aks_raw = strip_c_comments(kernel.read_text("xnu/files/iokit/Kernel/MiniAppleKeyStore.cpp"))
    aks_enum_m = re.search(r"enum\s*\{([^}]+)\};", aks_raw)
    aks_sels = {}
    if aks_enum_m:
        for name, val in RE_ENUM_ASSIGN.findall(aks_enum_m.group(1)):
            if name.startswith("kAKS"):
                aks_sels[name] = parse_int(val)
    check_selector_table(
        errors, "iokit_selectors.AppleKeyStore", sels.get("AppleKeyStore", {}), aks_sels,
        private_range=policy.get("aks_selector_private"),
    )

    # 2d. AppleCredentialManager DRCS commands
    acm_cmds = {}
    for rel in [
        "xnu/files/iokit/Kernel/MiniAppleCredentialManagerCore.h",
        "xnu/files/iokit/Kernel/MiniACMAcl.h",
    ]:
        if kernel.exists(rel):
            acm_cmds.update(scan_enum_prefix(kernel.read_text(rel), ("kACMCmd",)))
    check_selector_table(
        errors, "iokit_selectors.AppleCredentialManagerCmd", sels.get("AppleCredentialManagerCmd", {}), acm_cmds,
    )

    # 3. notifyd channels
    reg_notify = data.get("notifyd", {}).get("channels", {})
    priv_prefix = policy.get("notify_private_prefix", "com.annibale.exp.")
    for ch in sorted(reg_notify):
        if ch.startswith(priv_prefix):
            errors.append(f"notifyd.channels: {ch!r} uses reserved private prefix {priv_prefix!r}")
    code_notify = scan_notifyd_channels(kernel, userland)
    for ch, locs in sorted(code_notify.items()):
        if ch.startswith(priv_prefix):
            continue
        if ch not in reg_notify:
            errors.append(f"notifyd.channels: unregistered channel {ch!r} ({', '.join(sorted(locs))})")
    for ch in sorted(reg_notify):
        if ch not in code_notify:
            errors.append(f"notifyd.channels: stale registry entry {ch!r} not found in code")

    # Cross-component notifyd macro parity
    bkdm_rel = "userland/src/services/bkdm1_private.h"
    fod_rel = "userland/src/inject/inject_sb26_fod.c"
    if userland.exists(bkdm_rel) and userland.exists(fod_rel):
        m_bkdm = dict(RE_DEFINE_STR.findall(userland.read_text(bkdm_rel)))
        m_fod = dict(RE_DEFINE_STR.findall(userland.read_text(fod_rel)))
        if m_bkdm.get("ANNIBALE_FOD_HUD_NOTIFY") != m_fod.get("FOD_HUD_NOTIFY"):
            errors.append(
                f"notifyd parity mismatch: bkdm1_private.h ANNIBALE_FOD_HUD_NOTIFY="
                f"{m_bkdm.get('ANNIBALE_FOD_HUD_NOTIFY')!r} != inject_sb26_fod.c FOD_HUD_NOTIFY="
                f"{m_fod.get('FOD_HUD_NOTIFY')!r}"
            )

    # 4. NVRAM keys + annibale-boot-args allowlist parity
    nvram_sec = data.get("nvram", {})
    reg_nv_keys = nvram_sec.get("keys", {})
    nv_key_sources = {
        "annibale-boot-args": [
            (kernel, "xnuloader/loader_04b_nvram_bootargs.inc"),
            (userland, "userland/src/apps/annibale_settings_core.h"),
        ],
        "backlight-level": [(kernel, "xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp")],
        "backlight-nits": [(kernel, "xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp")],
    }
    for key, sources in nv_key_sources.items():
        if key not in reg_nv_keys:
            errors.append(f"nvram.keys: missing required NVRAM key {key!r}")
        for view, rel in sources:
            if view.exists(rel) and key not in view.read_text(rel):
                errors.append(f"nvram.keys: expected {key!r} in {view.repo.name}/{rel}")

    reg_allow = nvram_sec.get("annibale_boot_args", {}).get("allowlist", [])
    if len(reg_allow) != len(set(reg_allow)):
        errors.append("nvram.annibale_boot_args.allowlist contains duplicate keys")
    loader_allow, cat_allow = scan_bootarg_allowlists(kernel, userland)
    if set(reg_allow) != set(loader_allow):
        errors.append(
            f"nvram.annibale_boot_args.allowlist mismatch vs loader_04b_nvram_bootargs.inc: "
            f"only_toml={sorted(set(reg_allow) - set(loader_allow))}, "
            f"only_loader={sorted(set(loader_allow) - set(reg_allow))}"
        )
    if set(reg_allow) != set(cat_allow):
        errors.append(
            f"nvram.annibale_boot_args.allowlist mismatch vs annibale_settings_catalog.inc: "
            f"only_toml={sorted(set(reg_allow) - set(cat_allow))}, "
            f"only_catalog={sorted(set(cat_allow) - set(reg_allow))}"
        )

    counts = {
        "sysctls_annibale": len(reg_ann),
        "sysctls_kern_custom": len(reg_kern),
        "settings_catalog_sysctls": len(cat_sysctls),
        "iokit_selectors": sum(len(sels.get(k, {})) for k in (
            "AnnibaleGPU", "IOMobileFramebuffer", "IOMobileFramebufferNotify",
            "AppleKeyStore", "AppleCredentialManagerCmd",
        )),
        "notifyd_channels": len(reg_notify),
        "nvram_keys": len(reg_nv_keys),
        "nvram_bootarg_allowlist": len(reg_allow),
    }
    return errors, counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--toml", type=Path, default=DEFAULT_TOML, help="Path to numbers.toml registry")
    ap.add_argument("--root", type=Path, default=ROOT, help="Workspace root directory")
    ap.add_argument("--git-head", action="store_true", help="Read submodule files from committed HEAD instead of working tree")
    ap.add_argument("--summary", action="store_true", help="Print validated contract counts on success")
    args = ap.parse_args()

    try:
        data = tomllib.loads(args.toml.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"check-contracts: cannot load {args.toml}: {exc}", file=sys.stderr)
        return 1

    errors, counts = validate_contracts(data, args.root.resolve(), use_git_head=args.git_head)
    if errors:
        print(f"check-contracts: {len(errors)} contract violation(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.summary:
        print(
            "check-contracts: OK ("
            f"kern.annibale.*={counts['sysctls_annibale']}, "
            f"kern.*={counts['sysctls_kern_custom']}, "
            f"catalog_refs={counts['settings_catalog_sysctls']}, "
            f"iokit_selectors={counts['iokit_selectors']}, "
            f"notifyd={counts['notifyd_channels']}, "
            f"nvram_keys={counts['nvram_keys']}, "
            f"nvram_allowlist={counts['nvram_bootarg_allowlist']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
