#!/usr/bin/env python3
"""Offline unit tests for tools/release/source-terms.py."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RELEASE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("source_terms", RELEASE / "source-terms.py")
source_terms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(source_terms)


C_MIT_A = """/*
 * Copyright (c) 2024 Example Corp.
 *   and its subsidiaries.
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software to use, copy, modify, and distribute without restriction.
 */
int a(void) { return 0; }
"""

C_MIT_B = """// Copyright (c) 2025 Another Author.
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software to use, copy, modify, and distribute without restriction.
int b(void) { return 1; }
"""

SPDX_FILE = """/* SPDX-License-Identifier: BSD-2-Clause */
/* Copyright (c) 2026 Tagged Author.
 * Redistribution and use in source and binary forms are permitted.
 */
"""

PY_BSD = """#!/usr/bin/env python3
# Copyright (c) 2023 Script Co.
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met.
print("ok")
"""

NO_TERMS_PROSE = """/*
 * This helper verifies that a copyright notice string is parsed cleanly.
 * No license header appears in this file.
 */
"""


class SourceTermsTests(unittest.TestCase):
    def test_extracts_and_deduplicates_multiline_holders_across_comment_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.c").write_text(C_MIT_A, encoding="utf-8")
            (root / "b.cc").write_text(C_MIT_B, encoding="utf-8")
            (root / "spdx.c").write_text(SPDX_FILE, encoding="utf-8")
            (root / "tool.py").write_text(PY_BSD, encoding="utf-8")
            (root / "prose.c").write_text(NO_TERMS_PROSE, encoding="utf-8")
            (root / "bin.dat").write_bytes(b"\x00\x01Copyright 2024 Permission\x00")

            scanned, groups = source_terms.scan_files(
                sorted(root.iterdir()), root=root, include_spdx=False
            )
            self.assertEqual(scanned, 5)  # binary skipped
            self.assertEqual(len(groups), 2)

            by_first = {g["files"][0]: g for g in groups}
            self.assertEqual(by_first["a.c"]["files"], ["a.c", "b.cc"])
            self.assertEqual(
                by_first["a.c"]["holders"],
                [
                    "Copyright (c) 2024 Example Corp. and its subsidiaries.",
                    "Copyright (c) 2025 Another Author.",
                ],
            )
            self.assertEqual(by_first["tool.py"]["files"], ["tool.py"])

            # --include-spdx brings in spdx.c as a 3rd distinct notice
            _, groups_all = source_terms.scan_files(
                sorted(root.iterdir()), root=root, include_spdx=True
            )
            self.assertEqual(len(groups_all), 3)

    def test_cli_stdin_json_and_check_notices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.c").write_text(C_MIT_A, encoding="utf-8")
            (root / "tool.py").write_text(PY_BSD, encoding="utf-8")
            notices = root / "NOTICES.md"
            notices.write_text(
                "# Notices\n\nCopyright (c) 2024 Example Corp. and its subsidiaries.\n",
                encoding="utf-8",
            )

            # Missing Script Co. -> exit 1
            proc_fail = subprocess.run(
                [
                    sys.executable,
                    str(RELEASE / "source-terms.py"),
                    "--root", str(root),
                    "--check-notices", str(notices),
                    "-",
                ],
                input="a.c\ntool.py\n",
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_fail.returncode, 1)
            self.assertIn("tool.py", proc_fail.stderr)
            self.assertIn("--- a.c", proc_fail.stdout)
            self.assertNotIn(str(root), proc_fail.stdout)  # relative path only

            # Adding Script Co. -> exit 0 and clean JSON
            notices.write_text(
                notices.read_text(encoding="utf-8") + "Copyright (c) 2023 Script Co.\n",
                encoding="utf-8",
            )
            proc_ok = subprocess.run(
                [
                    sys.executable,
                    str(RELEASE / "source-terms.py"),
                    "--root", str(root),
                    "--check-notices", str(notices),
                    "--json",
                    str(root),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc_ok.stdout)
            self.assertEqual(payload["distinct_terms"], 2)
            self.assertEqual(payload["missing_from_notices"], [])


if __name__ == "__main__":
    unittest.main()
