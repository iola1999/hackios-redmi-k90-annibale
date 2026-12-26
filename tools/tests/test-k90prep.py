#!/usr/bin/env python3
"""Host regression test for tools/k90prep (pure-Go zero-dep release/IPSW/AEA/FAT16 preparation binary)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
K90PREP = ROOT / "tools/k90prep"
SKIP = 77


def main():
    go = shutil.which("go")
    if not go:
        print("SKIP: go toolchain not on PATH")
        return SKIP

    # Enforce zero third-party module dependencies in tools/k90prep/go.mod.
    gomod = (K90PREP / "go.mod").read_text()
    assert "require" not in gomod, "tools/k90prep/go.mod must remain zero-external-dep (stdlib only)"

    # 1. Run full Go unit tests with race detector.
    subprocess.run([go, "test", "-race", "-count=1", "./..."], cwd=K90PREP, check=True)

    # 2. Verify CGO_ENABLED=0 cross-compilation across host platforms.
    with tempfile.TemporaryDirectory(prefix="k90prep-xbuild-") as tmp:
        work = Path(tmp)
        host_bin = work / "k90prep"
        env_base = os.environ.copy()
        env_base["CGO_ENABLED"] = "0"
        subprocess.run([go, "build", "-o", str(host_bin), "."], cwd=K90PREP, env=env_base, check=True)

        for goos, goarch, suffix in (
            ("darwin", "arm64", ""),
            ("linux", "amd64", ""),
            ("linux", "arm64", ""),
            ("windows", "amd64", ".exe"),
        ):
            env = env_base.copy()
            env["GOOS"] = goos
            env["GOARCH"] = goarch
            out = work / f"k90prep-{goos}-{goarch}{suffix}"
            subprocess.run([go, "build", "-o", str(out), "."], cwd=K90PREP, env=env, check=True)
            assert out.stat().st_size > 0

        # 3. Smoke-test CLI wifi-mac round-trip with 0600 permissions.
        mac_file = work / "wifi-mac"
        subprocess.run([str(host_bin), "wifi-mac", "--mac", "24:AA:BB:CC:DD:EE", "-o", str(mac_file)], check=True)
        out = subprocess.run([str(host_bin), "wifi-mac", "--check", str(mac_file)], capture_output=True, text=True, check=True)
        assert out.stdout.strip() == "24:aa:bb:cc:dd:ee"
        assert (mac_file.stat().st_mode & 0o777) == 0o600

    print("ok  test-k90prep (go test -race, 4-target CGO_ENABLED=0 cross-compile, CLI smoke)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
