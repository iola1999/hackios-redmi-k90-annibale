#!/usr/bin/env python3
"""Host tests for docs/contracts/numbers.toml and tools/check-contracts.py."""
import copy
import importlib.util
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK_SCRIPT = ROOT / "tools/check-contracts.py"
TOML_PATH = ROOT / "docs/contracts/numbers.toml"

spec = importlib.util.spec_from_file_location("check_contracts", CHECK_SCRIPT)
check_contracts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_contracts)


def build_synthetic_workspace(base: Path) -> dict:
    """Create a minimal two-repo tree matching a valid contract dictionary."""
    k = base / "hackios-xnu-kernel"
    u = base / "hackios-xnu-userland"
    files = {
        k / "xnu/files/bsd/dev/annibale/sample.c": (
            'SYSCTL_INT(_kern_annibale, OID_AUTO, sample_val, CTLFLAG_RW, &v, 0, "d");\n'
            'SYSCTL_PROC(_kern, OID_AUTO, apfs_wstats, CTLTYPE_STRING, 0, 0, fn, "A", "d");\n'
        ),
        k / "xnu/files/iokit/Kernel/AnnibaleGPU.cpp": (
            "enum {\n"
            "  kDrmGemClose = 0x09,\n"
            "  kAnnibaleMemory = 0x7c,\n"
            "  kAnnibaleSurface = 0x7e,\n"
            "};\n"
        ),
        k / "tools/userland-driver/annibalemetal.m": "enum { kDrmGemClose = 0x09 };\n",
        k / "tools/userland-driver/annibaledrawable.m": "#define ANN_REQUEST_SURFACE 0x7e\n",
        u / "tools/mesa/annibale-drm/annibale_drm.c": (
            "#define ANNIBALE_GPU_SURFACE 0x7e\n"
            "#define GPU_REQUEST_MEMORY 0x7c\n"
        ),
        u / "tools/mesa/air/air_metal_texture.inc": (
            "ioctl(-1, _IOWR('d', 0x7c, struct req), &r);\n"
        ),
        k / "xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp": (
            "enum { kFBMethodSwapBegin = 4 };\n"
            "#define kFBNotifyVSync 5\n"
            "#define kFBNotifyTypes 8\n"
        ),
        k / "xnu/files/iokit/Kernel/MiniAppleKeyStore.cpp": (
            "enum { kAKSOpenCheck = 0x00, kAKSRefKey = 0x2b };\n"
        ),
        k / "xnu/files/iokit/Kernel/MiniAppleCredentialManagerCore.h": (
            "enum { kACMCmdContextCreate = 1 };\n"
        ),
        k / "xnu/files/iokit/Kernel/MiniACMAcl.h": (
            "enum { kACMCmdProcessAcl = 12 };\n"
        ),
        k / "xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp": (
            'dict->setObject("backlight-level", l);\n'
            'dict->setObject("backlight-nits", n);\n'
        ),
        k / "xnuloader/loader_04b_nvram_bootargs.inc": (
            'static const char k[] = "annibale-boot-args=";\n'
            'static const struct e tbl[] = { { "nfc", 0, 1 }, { "pmic_adc5", 0, 2 } };\n'
        ),
        u / "userland/src/apps/annibale_settings_core.h": (
            '#define ANN_SETTINGS_NVRAM_KEY "annibale-boot-args"\n'
            '#define ANN_SETTINGS_FOD_STYLE_NOTIFY "com.annibale.fod.style"\n'
        ),
        u / "userland/src/apps/annibale_settings_catalog.inc": (
            'static const struct s cat[] = {\n'
            '\t[ANN_SET_SAMPLE] = {\n'
            '\t\t.target_name = "kern.annibale.sample_val",\n'
            '\t},\n'
            '\t[ANN_SET_NFC] = {\n'
            '\t\t.delivery = ANN_DELIV_BOOT_ARG,\n'
            '\t\t.target_name = "nfc",\n'
            '\t},\n'
            '\t[ANN_SET_ADC5] = {\n'
            '\t\t.delivery = ANN_DELIV_BOOT_ARG,\n'
            '\t\t.target_name = "pmic_adc5",\n'
            '\t},\n'
            '};\n'
        ),
        u / "userland/src/services/bkdm1_private.h": (
            '#define ANNIBALE_FOD_HUD_NOTIFY "com.annibale.fp.hud"\n'
        ),
        u / "userland/src/inject/inject_sb26_fod.c": (
            '#define FOD_HUD_NOTIFY "com.annibale.fp.hud"\n'
        ),
    }
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    return {
        "policy": {
            "gpu_selector_private": [0x60, 0x6F],
            "fb_selector_private": [0xF0, 0xFF],
            "aks_selector_private": [0xF0, 0xFF],
            "notify_private_prefix": "com.annibale.exp.",
        },
        "iokit_selectors": {
            "AnnibaleGPU": {"kDrmGemClose": 0x09, "kAnnibaleMemory": 0x7C, "kAnnibaleSurface": 0x7E},
            "IOMobileFramebuffer": {"kFBMethodSwapBegin": 4},
            "IOMobileFramebufferNotify": {"kFBNotifyVSync": 5},
            "AppleKeyStore": {"kAKSOpenCheck": 0x00, "kAKSRefKey": 0x2B},
            "AppleCredentialManagerCmd": {"kACMCmdContextCreate": 1, "kACMCmdProcessAcl": 12},
        },
        "notifyd": {
            "channels": {
                "com.annibale.fod.style": {"desc": "style"},
                "com.annibale.fp.hud": {"desc": "hud"},
            },
        },
        "nvram": {
            "keys": {
                "annibale-boot-args": {"owner": "loader"},
                "backlight-level": {"owner": "bl"},
                "backlight-nits": {"owner": "bl"},
            },
            "annibale_boot_args": {"allowlist": ["nfc", "pmic_adc5"]},
        },
        "sysctls": {
            "kern_custom": {"apfs_wstats": {"type": "PROC", "source": "xnu/files/bsd/dev/annibale/sample.c"}},
            "kern_annibale": {"sample_val": {"type": "INT", "source": "xnu/files/bsd/dev/annibale/sample.c"}},
        },
    }


class ContractsTest(unittest.TestCase):
    def test_live_repository_contracts_pass(self):
        # Validate against committed submodule HEAD so parallel uncommitted WIP
        # in sibling tracks does not break host-test execution; default CLI mode
        # without --git-head still checks the live working tree strictly.
        res = subprocess.run(
            [sys.executable, str(CHECK_SCRIPT), "--git-head", "--summary"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        self.assertIn("check-contracts: OK", res.stdout)

    def test_git_head_vs_worktree_mode(self):
        with tempfile.TemporaryDirectory(prefix="contracts-git-") as td:
            base = Path(td)
            data = build_synthetic_workspace(base)
            for repo_name in ("hackios-xnu-kernel", "hackios-xnu-userland"):
                repo = base / repo_name
                subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
                subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
                subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
                subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
                subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)

            # Dirty working tree with an unregistered sysctl:
            # default working-tree mode catches it while --git-head validates committed HEAD.
            sample = base / "hackios-xnu-kernel/xnu/files/bsd/dev/annibale/sample.c"
            sample.write_text(
                sample.read_text() + 'SYSCTL_INT(_kern_annibale, OID_AUTO, wip_unreg, CTLFLAG_RW, &v, 0, "d");\n',
                encoding="utf-8",
            )
            wt_errs, _ = check_contracts.validate_contracts(data, base, use_git_head=False)
            self.assertTrue(any("wip_unreg" in e for e in wt_errs), wt_errs)
            head_errs, _ = check_contracts.validate_contracts(data, base, use_git_head=True)
            self.assertEqual(head_errs, [])

    def test_synthetic_baseline_and_mutations(self):
        with tempfile.TemporaryDirectory(prefix="contracts-test-") as td:
            base = Path(td)
            data = build_synthetic_workspace(base)
            errs, _ = check_contracts.validate_contracts(data, base)
            self.assertEqual(errs, [])

            # 1. Duplicate IOKit selector value
            mut = copy.deepcopy(data)
            mut["iokit_selectors"]["AppleKeyStore"]["kAKSRefKey"] = 0x00
            errs, _ = check_contracts.validate_contracts(mut, base)
            self.assertTrue(any("duplicate selector 0x0" in e for e in errs), errs)

            # 2. Private-range collision
            mut = copy.deepcopy(data)
            mut["iokit_selectors"]["AnnibaleGPU"]["kPrivLeak"] = 0x65
            errs, _ = check_contracts.validate_contracts(mut, base)
            self.assertTrue(any("reserved private range" in e for e in errs), errs)

            # 3. Unregistered kernel sysctl
            mut = copy.deepcopy(data)
            del mut["sysctls"]["kern_annibale"]["sample_val"]
            errs, _ = check_contracts.validate_contracts(mut, base)
            self.assertTrue(any("unregistered kernel sysctl kern.annibale.sample_val" in e for e in errs), errs)

            # 4. Stale sysctl in TOML
            mut = copy.deepcopy(data)
            mut["sysctls"]["kern_annibale"]["ghost_knob"] = {"type": "INT", "source": "none.c"}
            errs, _ = check_contracts.validate_contracts(mut, base)
            self.assertTrue(any("stale registry entry kern.annibale.ghost_knob" in e for e in errs), errs)

            # 5. Cross-repo GPU selector divergence (annibale_drm.c disagrees with kernel)
            drm_p = base / "hackios-xnu-userland/tools/mesa/annibale-drm/annibale_drm.c"
            orig_drm = drm_p.read_text()
            drm_p.write_text(orig_drm.replace("0x7e", "0x7d"))
            errs, _ = check_contracts.validate_contracts(data, base)
            drm_p.write_text(orig_drm)
            self.assertTrue(any("ANNIBALE_GPU_SURFACE=0x7d != AnnibaleGPU.kAnnibaleSurface=0x7e" in e for e in errs), errs)

            # 6. Cross-component notifyd macro divergence
            fod_p = base / "hackios-xnu-userland/userland/src/inject/inject_sb26_fod.c"
            orig_fod = fod_p.read_text()
            fod_p.write_text('#define FOD_HUD_NOTIFY "com.annibale.fp.typo"\n')
            errs, _ = check_contracts.validate_contracts(data, base)
            fod_p.write_text(orig_fod)
            self.assertTrue(any("notifyd parity mismatch" in e for e in errs), errs)

            # 7. NVRAM annibale-boot-args allowlist drift between loader and catalog
            mut = copy.deepcopy(data)
            mut["nvram"]["annibale_boot_args"]["allowlist"] = ["nfc"]
            errs, _ = check_contracts.validate_contracts(mut, base)
            self.assertTrue(any("allowlist mismatch vs loader_04b_nvram_bootargs.inc" in e for e in errs), errs)
            self.assertTrue(any("allowlist mismatch vs annibale_settings_catalog.inc" in e for e in errs), errs)

            # 8. Private notifyd experimental channel allowed in code without registry entry
            fod_p.write_text(orig_fod + 'notify_post("com.annibale.exp.trial");\n')
            errs, _ = check_contracts.validate_contracts(data, base)
            fod_p.write_text(orig_fod)
            self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
