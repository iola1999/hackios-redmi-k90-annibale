#!/usr/bin/env python3
"""Host regressions for batch scratch and stale worktree registrations."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1]


class BatchCleanupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name) / "workspace"
        self.tools = self.repo / "tools"
        self.tools.mkdir(parents=True)
        for name in ("check-batch-clean.py", "run-host-tests.py"):
            shutil.copyfile(TOOLS / name, self.tools / name)

    def check(self, *paths):
        return subprocess.run([sys.executable, self.tools / "check-batch-clean.py", *paths],
                              capture_output=True, text=True)

    def test_missing_directory_with_registered_worktree(self):
        kernel = self.repo / "hackios-xnu-kernel"
        subprocess.run(["git", "init", "-q", kernel], check=True)
        git = ["git", "-C", kernel]
        subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgSign=false", "commit", "-qm", "test", "--allow-empty"], check=True)
        scratch = self.repo / "batch"
        tree = scratch / "kernel"
        subprocess.run([*git, "worktree", "add", "--quiet", "--detach", tree], check=True)
        shutil.rmtree(scratch)
        result = self.check(scratch)
        self.assertEqual(result.returncode, 1)
        self.assertIn("worktree still registered", result.stderr)
        subprocess.run([*git, "worktree", "prune", "--expire=now"], check=True)
        self.assertEqual(self.check(scratch).returncode, 0)

    def test_existing_paths_including_dangling_link(self):
        link = self.repo / "broken"
        link.symlink_to(self.repo / "missing")
        result = self.check(self.tools, link)
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(link), result.stderr)
        self.assertIn(str(self.tools), result.stderr)

    def test_runner_releases_success_and_failure_outputs(self):
        kernel = self.repo / "hackios-xnu-kernel"
        tests = kernel / "tools/tests"
        tests.mkdir(parents=True)
        for index in (1, 2):
            (tests / f"test-fixture-{index}.py").write_text(
                "from pathlib import Path\nimport os, tempfile\n"
                "scratch = Path(tempfile.mkdtemp())\n"
                "assert scratch.parent == Path(os.environ['TMPDIR'])\n"
                "previous = Path('previous')\n"
                "if previous.exists(): assert not Path(previous.read_text()).exists()\n"
                "previous.write_text(str(scratch))\n"
                f"print('finished fixture {index}')\n"
                f"raise SystemExit({index - 1})\n")
        parent = self.repo / "tmp"
        parent.mkdir()
        result = subprocess.run([sys.executable, self.tools / "run-host-tests.py", "fixture"],
                                env={**os.environ, "TMPDIR": str(parent)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 passed, 0 skipped, 1 failed", result.stdout)
        self.assertIn("finished fixture 2", result.stdout)
        self.assertFalse(Path((kernel / "previous").read_text()).exists())
        self.assertEqual(list(parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
