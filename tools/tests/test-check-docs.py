#!/usr/bin/env python3
"""Host tests for tools/check-docs.py explicit-file fallback without .git metadata."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class CheckDocsTests(unittest.TestCase):
    def test_explicit_file_mode_works_without_git_directory(self):
        with tempfile.TemporaryDirectory(prefix="check-docs-") as directory:
            snapshot = Path(directory) / "snapshot"
            (snapshot / "tools").mkdir(parents=True)
            (snapshot / "docs").mkdir(parents=True)
            for name in ("check-docs.py", "unwrap_md.py"):
                shutil.copyfile(ROOT / "tools" / name, snapshot / "tools" / name)
            doc = snapshot / "docs/sample.md"
            doc.write_text("# Sample\n\n## 1. First\n\nSee [target](target.md#1-linked).\n", encoding="utf-8")
            (snapshot / "docs/target.md").write_text("# Target\n\n## 1. Linked\n\nOk.\n", encoding="utf-8")

            ok = subprocess.run(
                [sys.executable, str(snapshot / "tools/check-docs.py"), str(doc)],
                cwd=snapshot,
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

            bad = snapshot / "docs/broken.md"
            bad.write_text("# Broken\n\n## 2. Wrong Number\n\nSee [missing](nope.md).\n", encoding="utf-8")
            fail = subprocess.run(
                [sys.executable, str(snapshot / "tools/check-docs.py"), str(bad)],
                cwd=snapshot,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(fail.returncode, 0)
            self.assertIn("二级标题应以「## 1. 」开头", fail.stdout)
            self.assertIn("链接目标不存在：nope.md", fail.stdout)


if __name__ == "__main__":
    unittest.main()
