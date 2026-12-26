#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Host tests for tools/build-site.py (offline, zero network calls)."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build-site.py")
site = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(site)


SAMPLE_RELEASES = [
    {
        "tag_name": "v0.3.5",
        "name": "v0.3.5（2026-12-25）",
        "draft": False,
        "prerelease": True,
        "published_at": "2026-12-24T20:35:38Z",
        "html_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.5",
        "body_html": (
            "<h2>本版进展</h2><p>支持熄屏待机平均 0.29 W，示例模板字面量 <code>{{foo}}</code>。</p>"
            "<script>alert(1)</script>"
            "<a href=\"javascript:evil()\" onclick=\"bad()\">bad link</a>"
            "<a href=\"/iola1999/hackios-redmi-k90-annibale/issues/37\">#37</a>"
        ),
        "assets": [
            {
                "name": "hackios-k90-v0.3.5.tar.gz",
                "size": 18_503_192,
                "browser_download_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/download/v0.3.5/hackios-k90-v0.3.5.tar.gz",
                "digest": "sha256:" + "1" * 64,
            },
            {
                "name": "hackios-k90-v0.3.5.tar.gz.sha256",
                "size": 92,
                "browser_download_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/download/v0.3.5/hackios-k90-v0.3.5.tar.gz.sha256",
            },
        ],
    },
    {
        "tag_name": "v0.3.4",
        "name": "v0.3.4（2026-12-20）",
        "draft": False,
        "prerelease": False,
        "published_at": "2026-12-20T04:46:30Z",
        "html_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.4",
        "body_html": "<p>支持锁屏密码与控制中心录屏。</p><hr><p>Added passcode support and Control Center screen recording.</p>",
        "assets": [
            {
                "name": "hackios-k90-v0.3.4.tar.gz",
                "size": 18_383_601,
                "browser_download_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/download/v0.3.4/hackios-k90-v0.3.4.tar.gz",
                "digest": "sha256:" + "a" * 64,
            },
        ],
    },
    {
        "tag_name": "v0.3.6-draft",
        "name": "Draft",
        "draft": True,
        "prerelease": False,
        "published_at": "2026-12-26T00:00:00Z",
        "html_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.6-draft",
        "body_html": "<p>Unpublished draft</p>",
        "assets": [],
    },
]


class LanguageFilterTests(unittest.TestCase):
    def test_drops_opposite_language_and_handles_nested_tags(self) -> None:
        markup = '<div class="zh"><div>中文</div></div><div class="en"><span>English</span></div>'
        self.assertEqual(site.filter_language(markup, "zh"), '<div class="zh"><div>中文</div></div>')
        self.assertEqual(site.filter_language(markup, "en"), '<div class="en"><span>English</span></div>')

    def test_rewrites_data_en_attributes_and_internal_links(self) -> None:
        markup = (
            '<meta name="description" content="中文描述" data-en-content="English desc">'
            '<a href="/download/#sha">dl</a>'
            '<a class="lang-switch" href="/download/">中文</a>'
        )
        zh_out = site.filter_language(markup, "zh", en_paths={"/download/"})
        self.assertIn('content="中文描述"', zh_out)
        self.assertNotIn("data-en-content", zh_out)
        self.assertIn('href="/download/#sha"', zh_out)

        en_out = site.filter_language(markup, "en", en_paths={"/download/"})
        self.assertIn('content="English desc"', en_out)
        self.assertNotIn("data-en-content", en_out)
        self.assertIn('href="/en/download/#sha"', en_out)
        self.assertIn('class="lang-switch" href="/download/"', en_out)

    def test_ignores_script_raw_text_with_angle_brackets(self) -> None:
        markup = '<script>if (a < b) x("<span class=en>");</script><span class="zh">保留</span><span class="en">Drop</span>'
        out = site.filter_language(markup, "zh")
        self.assertIn('if (a < b) x("<span class=en>");', out)
        self.assertIn("保留", out)
        self.assertNotIn("Drop", out)


class SanitizerAndNotesTests(unittest.TestCase):
    def test_sanitizer_strips_scripts_event_handlers_and_javascript_urls(self) -> None:
        raw = (
            '<h1>Title</h1><script>evil()</script><style>body{display:none}</style>'
            '<p onclick="x()" style="color:red">Safe</p>'
            '<a href="javascript:alert(1)"><span>click</span></a>'
            '<a href="/iola1999/hackios-redmi-k90-annibale/issues/7"><span>#7</span></a>'
        )
        cleaned = site.sanitize_release_html(raw)
        self.assertIn("<h2>Title</h2>", cleaned)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn("evil()", cleaned)
        self.assertNotIn("display:none", cleaned)
        self.assertNotIn("onclick", cleaned)
        self.assertNotIn("javascript:", cleaned)
        self.assertIn("<span><span>click</span></span>", cleaned)
        self.assertIn('<a href="https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7" rel="noopener"><span>#7</span></a>', cleaned)

    def test_split_release_notes_handles_zh_only_and_bilingual(self) -> None:
        zh_only = site.split_release_notes("<p>仅包含中文说明的发布记录。</p>")
        self.assertIsNotNone(zh_only["zh"])
        self.assertIsNone(zh_only["en"])

        bilingual = site.split_release_notes("<p>中文更新说明。</p><hr><p>English release notes.</p>")
        self.assertIn("中文更新说明", bilingual["zh"] or "")
        self.assertIn("English release notes", bilingual["en"] or "")


class SafetyAndBuildTests(unittest.TestCase):
    def test_output_dir_safety_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            foreign = tmp_path / "foreign"
            foreign.mkdir()
            (foreign / "keep.txt").write_text("do not delete", encoding="utf-8")
            with self.assertRaises(SystemExit):
                site.validate_output_dir(str(foreign), site.DEFAULT_SRC)
            self.assertTrue((foreign / "keep.txt").exists())

            symlink = tmp_path / "out-link"
            os.symlink(tmp_path, symlink)
            with self.assertRaises(SystemExit):
                site.validate_output_dir(str(symlink), site.DEFAULT_SRC)

            with self.assertRaises(SystemExit):
                site.validate_output_dir(str(site.DEFAULT_SRC / "download"), site.DEFAULT_SRC)

    def test_refuses_fixture_inside_output_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            site.prepare_output_dir(out)
            inside = out / "releases.json"
            inside.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "must be outside --out"):
                site.main(["--out", str(out), "--releases-json", str(inside)])
            self.assertTrue(inside.exists())

    def test_refuses_release_list_without_archives(self) -> None:
        no_archive = [{
            "tag_name": "v0.1.0",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-11-01T00:00:00Z",
            "html_url": "https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.0",
            "body_html": "<p>Notes</p>",
            "assets": [],
        }]
        with self.assertRaisesRegex(SystemExit, "archive asset"):
            site.select_download_release(site.normalize_releases(no_archive))

    def test_end_to_end_offline_build_and_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fixture = tmp_path / "releases.json"
            fixture.write_text(json.dumps(SAMPLE_RELEASES, ensure_ascii=False), encoding="utf-8-sig")
            out = tmp_path / "site-out"

            with patch.object(site, "git_last_modified", return_value="2026-12-27"):
                rc = site.main(["--out", str(out), "--releases-json", str(fixture)])
            self.assertEqual(rc, 0)

            # Primary Chinese pages and secondary English pages exist with GitHub Pages project subpath.
            base_path = "/hackios-redmi-k90-annibale"
            zh_home = (out / "index.html").read_text(encoding="utf-8")
            en_home = (out / "en" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<meta name="color-scheme" content="light dark">', zh_home)
            self.assertIn(f'<link rel="stylesheet" href="{base_path}/site.css">', zh_home)
            self.assertIn(f'href="{base_path}/download/"', zh_home)
            self.assertIn('role="region"', zh_home)
            self.assertIn("v0.3.4", zh_home)  # Prefers stable v0.3.4 over prerelease v0.3.5
            self.assertIn("Native iOS 26 on REDMI K90", en_home)
            self.assertNotIn("REDMI K90 运行原生 iOS 26", en_home)
            self.assertIn("<title>Native iOS 26 on REDMI K90 · HackiOS annibale</title>", en_home)
            self.assertIn(f'<li><a href="{base_path}/en/" aria-current="page">', en_home)
            self.assertIn(f'class="lang-switch" href="{base_path}/"', en_home)
            self.assertNotIn('site-brand" href="/en/" aria-current', en_home)

            zh_download = (out / "download" / "index.html").read_text(encoding="utf-8")
            self.assertIn("hackios-k90-v0.3.4.tar.gz", zh_download)
            self.assertIn("a" * 64, zh_download)
            self.assertIn('<nav class="breadcrumb"', zh_download)
            self.assertIn(f'<a href="{base_path}/">', zh_download)

            robots = (out / "robots.txt").read_text(encoding="utf-8")
            self.assertIn(f"Sitemap: {site.DEFAULT_BASE_URL}/sitemap.xml", robots)

            # Pre-release v0.3.5 preserves literal {{foo}} in notes without crashing, strips XSS, skips drafts.
            v35_page = (out / "releases" / "0.3.5" / "index.html").read_text(encoding="utf-8")
            self.assertIn("<code>{{foo}}</code>", v35_page)
            self.assertNotIn("alert(1)", v35_page)
            self.assertNotIn("javascript:", v35_page)
            self.assertIn("https://github.com/iola1999/hackios-redmi-k90-annibale/issues/37", v35_page)
            self.assertFalse((out / "releases" / "0.3.6-draft").exists())

            en_v34 = (out / "en" / "releases" / "0.3.4" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Control Center screen recording", en_v34)
            self.assertNotIn("支持锁屏密码", en_v34)

            sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn(f"{site.DEFAULT_BASE_URL}/en/releases/0.3.5/", sitemap)

            # Custom root domain (--base-url without subpath) emits clean root-relative links.
            root_out = tmp_path / "site-root"
            with patch.object(site, "git_last_modified", return_value="2026-12-27"):
                rc = site.main([
                    "--out", str(root_out),
                    "--releases-json", str(fixture),
                    "--base-url", "https://hackios.example.com",
                ])
            self.assertEqual(rc, 0)
            root_home = (root_out / "index.html").read_text(encoding="utf-8")
            self.assertIn('<link rel="stylesheet" href="/site.css">', root_home)
            self.assertIn('href="/download/"', root_home)
            self.assertIn("Sitemap: https://hackios.example.com/sitemap.xml", (root_out / "robots.txt").read_text(encoding="utf-8"))

            # Idempotent rebuild replaces stale files inside owned output dir.
            stale = out / "stale.html"
            stale.write_text("stale", encoding="utf-8")
            with patch.object(site, "git_last_modified", return_value="2026-12-27"):
                site.main(["--out", str(out), "--releases-json", str(fixture)])
            self.assertFalse(stale.exists())

            # Self-verifier catches missing base_path prefix and broken internal links.
            broken = out / "broken.html"
            broken.write_text(
                '<!doctype html><html lang="zh-Hans" data-lang="zh"><head>'
                '<meta name="color-scheme" content="light dark"></head>'
                '<body><a href="/download/">unprefixed</a></body></html>',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(SystemExit, "missing base path /hackios-redmi-k90-annibale"):
                site.verify_site(out, base_path=base_path)
            broken.write_text(
                '<!doctype html><html lang="zh-Hans" data-lang="zh"><head>'
                '<meta name="color-scheme" content="light dark"></head>'
                f'<body><a href="{base_path}/does-not-exist/">bad</a></body></html>',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(SystemExit, f"broken internal link {base_path}/does-not-exist/"):
                site.verify_site(out, base_path=base_path)


if __name__ == "__main__":
    unittest.main()
