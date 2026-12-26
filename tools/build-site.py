#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Clean-room bilingual static site generator for HackiOS REDMI K90 GitHub Releases.

Builds static Chinese (zh-Hans, default at `/`) and English (en, under `/en/`)
pages from `site/` templates and GitHub Releases metadata (live API or offline
`--releases-json` fixture). Uses Python standard library only.
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC = ROOT / "site"
DEFAULT_OUT = ROOT / "out" / "site"
DEFAULT_REPO = "iola1999/hackios-redmi-k90-annibale"
DEFAULT_BASE_URL = "https://iola1999.github.io/hackios-redmi-k90-annibale"
MARKER_FILE = ".hackios-site-build"

LANGS = ("zh", "en")
OTHER_LANG = {"zh": "en", "en": "zh"}
HTML_LANG = {"zh": "zh-Hans", "en": "en"}
OG_LOCALE = {"zh": "zh_CN", "en": "en_US"}
SITE_NAME = "HackiOS REDMI K90"
HOME_LABEL = {"zh": "首页", "en": "Home"}
RELEASES_LABEL = {"zh": "版本", "en": "Releases"}
BREADCRUMB_LABEL = {"zh": "面包屑导航", "en": "Breadcrumbs"}
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img",
    "input", "link", "meta", "param", "source", "track", "wbr",
})
ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".zip")

SAFE_NOTE_TAGS = frozenset({
    "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "a",
    "code", "pre", "strong", "em", "blockquote", "hr", "br",
    "table", "thead", "tbody", "tr", "th", "td", "del", "span",
})
DROP_CONTENT_TAGS = frozenset({
    "script", "style", "iframe", "object", "embed", "svg", "math", "template",
})


def fail(message: str) -> None:
    raise SystemExit(f"build-site: {message}")


def format_date(iso_text: str, lang: str) -> str:
    parsed = datetime.date.fromisoformat(iso_text[:10])
    if lang == "zh":
        return f"{parsed.year} 年 {parsed.month} 月 {parsed.day} 日"
    return f"{MONTHS[parsed.month - 1]} {parsed.day}, {parsed.year}"


def strip_tags(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def site_base_path(base_url: str) -> str:
    return urlsplit(base_url).path.rstrip("/")


def page_url(base_url: str, page_path: str, lang: str) -> str:
    prefix = "" if lang == "zh" else "/en"
    return base_url.rstrip("/") + prefix + page_path


def git_last_modified(root: Path, *paths: Path) -> str:
    rel_paths = []
    for path in paths:
        try:
            rel_paths.append(str(path.resolve().relative_to(root.resolve())))
        except ValueError:
            continue
    if rel_paths:
        res = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%cs", "--", *rel_paths],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    return datetime.date.today().isoformat()


def _format_attrs(attrs: list[tuple[str, str | None]]) -> str:
    parts = []
    for name, value in attrs:
        if value is None:
            parts.append(f" {name}")
        else:
            parts.append(f' {name}="{html.escape(value, quote=True)}"')
    return "".join(parts)


class _LanguageFilter(HTMLParser):
    """Filters dual-language HTML templates to a single target language."""

    def __init__(
        self,
        lang: str,
        en_paths: set[str] | None = None,
        base_path: str = "",
    ) -> None:
        super().__init__(convert_charrefs=False)
        self.lang = lang
        self.other = OTHER_LANG[lang]
        self.en_paths = en_paths or set()
        self.base_path = base_path.rstrip("/")
        self.drop_stack: list[str] = []
        self.out: list[str] = []

    def _prefix_base_path(self, value: str) -> str:
        if not self.base_path or not value.startswith("/") or value.startswith("//"):
            return value
        if value == self.base_path or value.startswith(self.base_path + "/"):
            return value
        return self.base_path + value

    def _class_tokens(self, attrs: list[tuple[str, str | None]]) -> list[str]:
        for name, value in attrs:
            if name.lower() == "class" and value:
                return value.split()
        return []

    def _rewrite_attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
        overrides: dict[str, str] = {}
        cleaned: list[tuple[str, str | None]] = []
        classes = set(self._class_tokens(attrs))
        for name, value in attrs:
            low = name.lower()
            if low.startswith("data-en-"):
                overrides[low[8:]] = value or ""
                continue
            cleaned.append((name, value))

        if self.lang == "en" and overrides:
            updated: list[tuple[str, str | None]] = []
            seen: set[str] = set()
            for name, value in cleaned:
                low = name.lower()
                if low in overrides:
                    updated.append((name, overrides[low]))
                    seen.add(low)
                else:
                    updated.append((name, value))
            for key, value in overrides.items():
                if key not in seen:
                    updated.append((key, value))
            cleaned = updated

        if tag in ("a", "link", "img", "script"):
            rewritten: list[tuple[str, str | None]] = []
            for name, value in cleaned:
                low = name.lower()
                if low in ("href", "src") and value and value.startswith("/") and not value.startswith("//"):
                    if (
                        self.lang == "en"
                        and tag == "a"
                        and low == "href"
                        and "lang-switch" not in classes
                        and self.en_paths
                    ):
                        split = urlsplit(value)
                        if split.path in self.en_paths:
                            query = f"?{split.query}" if split.query else ""
                            frag = f"#{split.fragment}" if split.fragment else ""
                            value = f"/en{split.path}{query}{frag}"
                    value = self._prefix_base_path(value)
                rewritten.append((name, value))
            cleaned = rewritten

        return cleaned

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if self.drop_stack:
            if low not in VOID_TAGS:
                self.drop_stack.append(low)
            return
        if self.other in self._class_tokens(attrs):
            if low not in VOID_TAGS:
                self.drop_stack.append(low)
            return
        rewritten = self._rewrite_attrs(low, attrs)
        self.out.append(f"<{tag}{_format_attrs(rewritten)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if self.drop_stack or self.other in self._class_tokens(attrs):
            return
        rewritten = self._rewrite_attrs(low, attrs)
        self.out.append(f"<{tag}{_format_attrs(rewritten)}/>")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if self.drop_stack:
            if low in self.drop_stack:
                while self.drop_stack:
                    popped = self.drop_stack.pop()
                    if popped == low:
                        break
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.drop_stack:
            self.out.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self.drop_stack:
            self.out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self.drop_stack:
            self.out.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        if not self.drop_stack:
            self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        if not self.drop_stack:
            self.out.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        if not self.drop_stack:
            self.out.append(f"<?{data}>")


def filter_language(
    markup: str,
    lang: str,
    en_paths: set[str] | None = None,
    base_path: str = "",
) -> str:
    parser = _LanguageFilter(lang, en_paths=en_paths, base_path=base_path)
    parser.feed(markup)
    parser.close()
    if parser.drop_stack:
        fail(f"unclosed opposite-language element(s): {parser.drop_stack}")
    return "".join(parser.out)


class _ReleaseSanitizer(HTMLParser):
    """Allowlist HTML sanitizer for untrusted GitHub release HTML notes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.drop_depth = 0
        self.a_stack: list[str] = []
        self.out: list[str] = []

    def _safe_href(self, raw_href: str) -> str | None:
        href = raw_href.strip()
        if not href:
            return None
        if href.startswith("/"):
            return "https://github.com" + href
        if href.startswith("#"):
            return href
        scheme = urlsplit(href).scheme.lower()
        if scheme in ("http", "https"):
            return href
        return None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if self.drop_depth:
            if low in DROP_CONTENT_TAGS:
                self.drop_depth += 1
            return
        if low in DROP_CONTENT_TAGS:
            self.drop_depth = 1
            return
        if low == "h1":
            low = "h2"
        if low not in SAFE_NOTE_TAGS:
            return
        if low == "a":
            href = None
            for name, value in attrs:
                if name.lower() == "href" and value:
                    href = self._safe_href(value)
                    break
            if href:
                safe_attrs = [("href", href)]
                if href.startswith(("http://", "https://")):
                    safe_attrs.append(("rel", "noopener"))
                self.a_stack.append("a")
                self.out.append(f"<a{_format_attrs(safe_attrs)}>")
            else:
                self.a_stack.append("span")
                self.out.append("<span>")
            return
        self.out.append(f"<{low}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if self.drop_depth or low in DROP_CONTENT_TAGS:
            return
        if low in ("br", "hr"):
            self.out.append(f"<{low}>")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if self.drop_depth:
            if low in DROP_CONTENT_TAGS:
                self.drop_depth -= 1
            return
        if low == "h1":
            low = "h2"
        if low == "a":
            if self.a_stack:
                self.out.append(f"</{self.a_stack.pop()}>")
            return
        if low in SAFE_NOTE_TAGS and low not in VOID_TAGS:
            self.out.append(f"</{low}>")

    def handle_data(self, data: str) -> None:
        if not self.drop_depth:
            self.out.append(html.escape(data, quote=False))


def sanitize_release_html(fragment: str) -> str:
    parser = _ReleaseSanitizer()
    parser.feed(fragment)
    parser.close()
    return "".join(parser.out).strip()


def plain_body_to_html(body: str) -> str:
    blocks = [part.strip() for part in re.split(r"\n\s*\n", body.strip()) if part.strip()]
    return "\n".join(f"<p>{html.escape(block)}</p>" for block in blocks)


def is_mostly_chinese(fragment: str) -> bool:
    text = strip_tags(fragment)
    han = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return han > 0 and han >= 0.15 * max(latin, 1)


def split_release_notes(raw_html: str) -> dict[str, str | None]:
    sanitized = sanitize_release_html(raw_html)
    if not sanitized:
        return {"zh": None, "en": None}
    parts = [p.strip() for p in re.split(r"(?i)<hr\s*/?>", sanitized) if p.strip()]
    if len(parts) <= 1:
        if is_mostly_chinese(sanitized):
            return {"zh": sanitized, "en": None}
        return {"zh": None, "en": sanitized}

    flags = [is_mostly_chinese(p) for p in parts]
    if all(flags):
        return {"zh": sanitized, "en": None}
    if not any(flags):
        return {"zh": None, "en": sanitized}

    first_is_zh = flags[0]
    split_at = next(i for i, flag in enumerate(flags) if flag != first_is_zh)
    head_part = "<hr>".join(parts[:split_at])
    tail_part = "<hr>".join(parts[split_at:])
    if first_is_zh:
        return {"zh": head_part, "en": tail_part}
    return {"zh": tail_part, "en": head_part}


def fetch_releases(repo: str) -> list[dict]:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    results: list[dict] = []
    page = 1
    while True:
        headers = {
            "Accept": "application/vnd.github.html+json",
            "User-Agent": "hackios-k90-site-builder",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}",
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            batch = json.load(resp)
        if not isinstance(batch, list):
            fail("GitHub API returned unexpected payload for releases")
        results.extend(batch)
        if len(batch) < 100:
            return results
        page += 1


def _extract_sha256(asset: dict) -> str:
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:") and len(digest) == 71:
        return digest[7:]
    return ""


def normalize_releases(raw: list[dict], include_prereleases: bool = True) -> list[dict]:
    normalized: list[dict] = []
    for item in raw:
        if item.get("draft") or not item.get("published_at"):
            continue
        is_pre = bool(item.get("prerelease"))
        if is_pre and not include_prereleases:
            continue
        tag = str(item["tag_name"])
        version = tag[1:] if tag.startswith("v") else tag
        assets = item.get("assets") or []
        archive = next(
            (a for a in assets if str(a.get("name", "")).endswith(ARCHIVE_SUFFIXES)),
            None,
        )
        sha_asset = None
        if archive:
            expected_sha = str(archive["name"]) + ".sha256"
            sha_asset = next((a for a in assets if a.get("name") == expected_sha), None)
        raw_html = item.get("body_html")
        if raw_html is None:
            raw_html = plain_body_to_html(str(item.get("body") or ""))
        notes = split_release_notes(str(raw_html))
        normalized.append({
            "tag": tag,
            "version": version,
            "name": str(item.get("name") or tag),
            "prerelease": is_pre,
            "date": str(item["published_at"])[:10],
            "published_at": str(item["published_at"]),
            "html_url": str(item["html_url"]),
            "archive": archive,
            "sha_asset": sha_asset,
            "sha256": _extract_sha256(archive) if archive else "",
            "notes": notes,
        })
    normalized.sort(key=lambda r: r["published_at"], reverse=True)
    return normalized


def select_download_release(releases: list[dict]) -> dict:
    with_archive = [r for r in releases if r["archive"]]
    if not with_archive:
        fail("no release contains a downloadable archive asset (.tar.gz/.tgz/.zip)")
    stable = [r for r in with_archive if not r["prerelease"]]
    return stable[0] if stable else with_archive[0]


def render_breadcrumbs(crumbs: list[tuple[dict[str, str], str]], lang: str) -> str:
    if not crumbs:
        return ""
    items = []
    for idx, (label, path) in enumerate(crumbs):
        text = html.escape(label[lang])
        if idx == len(crumbs) - 1:
            items.append(f'<li><a href="{path}" aria-current="page">{text}</a></li>')
        else:
            items.append(f'<li><a href="{path}">{text}</a></li>')
    aria = html.escape(BREADCRUMB_LABEL[lang], quote=True)
    return f'<nav class="breadcrumb" aria-label="{aria}"><ol>{"".join(items)}</ol></nav>'


def mark_current_nav(header_html: str, page_path: str) -> str:
    active = "/releases/" if page_path.startswith("/releases/") else page_path
    return header_html.replace(f'<li><a href="{active}">', f'<li><a href="{active}" aria-current="page">', 1)


def render_head(
    page: dict,
    lang: str,
    title: str,
    description: str,
    base_url: str,
) -> str:
    canonical = page_url(base_url, page["path"], lang)
    base_path = site_base_path(base_url)
    alt_lang = OTHER_LANG[lang]
    safe_title = html.escape(title, quote=True)
    safe_desc = html.escape(description, quote=True)
    tags = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="color-scheme" content="light dark">',
        f'<link rel="stylesheet" href="{base_path}/site.css">',
        f'<link rel="canonical" href="{canonical}">',
        f'<link rel="alternate" hreflang="zh-Hans" href="{page_url(base_url, page["path"], "zh")}">',
        f'<link rel="alternate" hreflang="en" href="{page_url(base_url, page["path"], "en")}">',
        f'<link rel="alternate" hreflang="x-default" href="{page_url(base_url, page["path"], "zh")}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{SITE_NAME}">',
        f'<meta property="og:url" content="{canonical}">',
        f'<meta property="og:title" content="{safe_title}">',
        f'<meta property="og:description" content="{safe_desc}">',
        f'<meta property="og:locale" content="{OG_LOCALE[lang]}">',
        f'<meta property="og:locale:alternate" content="{OG_LOCALE[alt_lang]}">',
    ]
    graph: list[dict] = []
    web_page: dict = {
        "@type": "WebPage",
        "@id": canonical + "#page",
        "url": canonical,
        "name": title,
        "description": description,
        "inLanguage": HTML_LANG[lang],
        "dateModified": page["modified"],
    }
    if page["crumbs"]:
        crumb_list = {
            "@type": "BreadcrumbList",
            "@id": canonical + "#breadcrumbs",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": idx + 1,
                    "name": label[lang],
                    "item": page_url(base_url, path, lang),
                }
                for idx, (label, path) in enumerate(page["crumbs"])
            ],
        }
        web_page["breadcrumb"] = {"@id": crumb_list["@id"]}
        graph.append(crumb_list)
    graph.append(web_page)
    ld_json = json.dumps(
        {"@context": "https://schema.org", "@graph": graph},
        ensure_ascii=False,
        indent=2,
    ).replace("</", "<\\/")
    tags.append(f'<script type="application/ld+json">\n{ld_json}\n</script>')
    return "\n".join(tags)


def render_page(
    source: str,
    lang: str,
    page: dict,
    context: dict[str, str],
    partials: dict[str, str],
    en_paths: set[str],
    base_url: str,
    raw_notes_html: str | None = None,
) -> str:
    alt_lang = OTHER_LANG[lang]
    base_path = site_base_path(base_url)
    values = dict(context)
    values["alt_lang_url"] = (
        page["path"] if alt_lang == "zh" else "/en" + page["path"]
    )
    values["alt_hreflang"] = HTML_LANG[alt_lang]

    header_html = mark_current_nav(partials["header"], page["path"])
    rendered = (
        source.replace("<!--#header-->", header_html)
        .replace("<!--#footer-->", partials["footer"])
        .replace("<!--#breadcrumbs-->", render_breadcrumbs(page["crumbs"], lang))
    )

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            fail(f"{page['path']}: missing template value {{{{{key}}}}}")
        return html.escape(values[key], quote=True)

    rendered = re.sub(r"\{\{(\w+)\}\}", substitute, rendered)
    rendered = filter_language(rendered, lang, en_paths=en_paths, base_path=base_path)
    rendered, count = re.subn(
        r'<html\s+lang="[^"]*">',
        f'<html lang="{HTML_LANG[lang]}" data-lang="{lang}">',
        rendered,
        count=1,
    )
    if count != 1:
        fail(f"{page['path']}: missing root <html> tag with lang attribute")

    title_match = re.search(r"<title>(.*?)</title>", rendered, re.S)
    if not title_match:
        fail(f"{page['path']}: missing <title>")
    title = strip_tags(filter_language(title_match.group(1), lang))
    rendered = (
        rendered[: title_match.start()]
        + f"<title>{html.escape(title, quote=False)}</title>"
        + rendered[title_match.end() :]
    )
    desc_match = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', rendered)
    if not desc_match:
        fail(f"{page['path']}: missing meta description")
    description = html.unescape(desc_match.group(1))
    rendered = rendered.replace(
        "<!--#head-->",
        render_head(page, lang, title, description, base_url),
        1,
    )
    if raw_notes_html is not None:
        rendered = rendered.replace("<!--@release-notes@-->", raw_notes_html, 1)
    return rendered


def build_releases_index_source(releases: list[dict]) -> str:
    def render_list(lang: str) -> str:
        rows = []
        for rel in releases:
            badge = ""
            if rel["prerelease"]:
                label = "测试版" if lang == "zh" else "Pre-release"
                badge = f' <span class="badge">{label}</span>'
            size = (
                f" · {rel['archive']['size'] / 1e6:.1f} MB"
                if rel["archive"]
                else ""
            )
            fallback = (
                " · Chinese notes only"
                if lang == "en" and not rel["notes"]["en"] and rel["notes"]["zh"]
                else ""
            )
            tag_esc = html.escape(rel["tag"])
            ver_esc = html.escape(rel["version"])
            rows.append(
                f'<li><span><a href="/releases/{ver_esc}/">{tag_esc}</a>{badge}</span>'
                f'<span class="muted">{format_date(rel["date"], lang)}{size}{fallback}</span></li>'
            )
        return "\n".join(rows)

    return f"""<!doctype html>
<html lang="zh-Hans">
<head>
<!--#head-->
<title><span class="zh">版本发布说明 · HackiOS REDMI K90</span><span class="en">Releases · HackiOS REDMI K90</span></title>
<meta name="description" content="HackiOS REDMI K90 所有版本的发布日期、安装包体积与更新说明。" data-en-content="All HackiOS REDMI K90 releases, newest first, with archive sizes and release notes.">
</head>
<body>
<!--#header-->
<main class="container">
  <!--#breadcrumbs-->
  <h1><span class="zh">版本发布说明</span><span class="en">Releases</span></h1>
  <p class="lede zh">按发布时间从新到旧列出全部版本。测试版可能包含尚未完成完整回归的新功能，请按需选用。</p>
  <p class="lede en">Published releases ordered newest first. Pre-releases may contain work still undergoing on-device regression testing.</p>
  <ul class="release-list zh">
{render_list("zh")}
  </ul>
  <ul class="release-list en">
{render_list("en")}
  </ul>
</main>
<!--#footer-->
</body>
</html>
"""


def build_release_detail_source(rel: dict, lang: str) -> tuple[str, str]:
    tag_esc = html.escape(rel["tag"])
    date_text = format_date(rel["date"], lang)
    if lang == "zh":
        title = f"HackiOS REDMI K90 {rel['tag']} 更新说明"
        desc = f"HackiOS REDMI K90 {rel['tag']}（{date_text}发布）更新说明与下载链接。"
        dl_label = "下载压缩包"
        sha_label = "SHA-256 校验文件"
        gh_label = "在 GitHub 查看"
        badge = ' <span class="badge">测试版</span>' if rel["prerelease"] else ""
        body_html = rel["notes"]["zh"] or rel["notes"]["en"] or "<p>本版本暂无更新说明。</p>"
    else:
        title = f"HackiOS REDMI K90 {rel['tag']} Release Notes"
        desc = f"Release notes and download links for HackiOS REDMI K90 {rel['tag']} ({date_text})."
        dl_label = "Download Archive"
        sha_label = "SHA-256 Checksum"
        gh_label = "View on GitHub"
        badge = ' <span class="badge">Pre-release</span>' if rel["prerelease"] else ""
        if rel["notes"]["en"]:
            body_html = rel["notes"]["en"]
        elif rel["notes"]["zh"]:
            body_html = (
                "<p class=\"muted\">English translation is not available for this release; showing the original Chinese notes.</p>\n"
                + rel["notes"]["zh"]
            )
        else:
            body_html = "<p>No release notes provided for this release.</p>"

    meta = [f"<span>{html.escape(date_text)}</span>"]
    if rel["archive"]:
        url = html.escape(str(rel["archive"]["browser_download_url"]), quote=True)
        size_mb = f"{rel['archive']['size'] / 1e6:.1f} MB"
        meta.append(f'<span><a href="{url}" rel="noopener">{dl_label}</a> ({size_mb})</span>')
    if rel["sha_asset"]:
        sha_url = html.escape(str(rel["sha_asset"]["browser_download_url"]), quote=True)
        meta.append(f'<span><a href="{sha_url}" rel="noopener">{sha_label}</a></span>')
    gh_url = html.escape(rel["html_url"], quote=True)
    meta.append(f'<span><a href="{gh_url}" rel="noopener">{gh_label}</a></span>')

    sha_line = ""
    if rel["sha256"]:
        sha_line = f"<p class=\"muted\">SHA-256: <code>{html.escape(rel['sha256'])}</code></p>"

    template = f"""<!doctype html>
<html lang="zh-Hans">
<head>
<!--#head-->
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc, quote=True)}">
</head>
<body>
<!--#header-->
<main class="container">
  <!--#breadcrumbs-->
  <h1>{tag_esc}{badge}</h1>
  <p class="meta-bar">{"".join(meta)}</p>
  {sha_line}
  <div class="notes">
<!--@release-notes@-->
  </div>
</main>
<!--#footer-->
</body>
</html>
"""
    return template, body_html


def validate_output_dir(out_arg: str, src_dir: Path) -> Path:
    given = Path(out_arg)
    if given.is_symlink():
        fail(f"--out {given} must not be a symbolic link")
    out_dir = given.resolve()
    src_resolved = src_dir.resolve()
    if out_dir == src_resolved or src_resolved in out_dir.parents or out_dir in src_resolved.parents:
        fail(f"--out {out_dir} overlaps source directory {src_resolved}")
    if out_dir.exists():
        if not out_dir.is_dir():
            fail(f"--out {out_dir} exists and is not a directory")
        has_entries = any(out_dir.iterdir())
        if has_entries and not (out_dir / MARKER_FILE).is_file():
            fail(f"--out {out_dir} is non-empty and was not created by build-site.py")
    return out_dir


def prepare_output_dir(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    (out_dir / MARKER_FILE).write_text(
        "Generated by tools/build-site.py. Safe for build-site.py to recreate.\n",
        encoding="utf-8",
    )


def verify_site(out_dir: Path, base_path: str = "") -> None:
    norm_base = base_path.rstrip("/")
    errors: list[str] = []
    for html_file in sorted(out_dir.rglob("*.html")):
        rel = "/" + html_file.relative_to(out_dir).as_posix()
        content = html_file.read_text(encoding="utf-8")
        lang_match = re.search(r'<html\s+lang="[^"]*"\s+data-lang="(zh|en)"', content)
        if not lang_match:
            errors.append(f"{rel}: missing data-lang on <html>")
            continue
        lang = lang_match.group(1)
        other = OTHER_LANG[lang]
        outside_notes = re.sub(r'<div class="notes">.*?</div>', "", content, flags=re.S)
        for marker in ("{{", "<!--#", "<!--@release-notes@-->"):
            if marker in outside_notes:
                errors.append(f"{rel}: unresolved template marker {marker!r}")
        if '<meta name="color-scheme" content="light dark">' not in content:
            errors.append(f"{rel}: missing color-scheme meta tag")
        if re.search(r'(?:href|src)\s*=\s*["\']\s*javascript:', content, re.I):
            errors.append(f"{rel}: unsafe javascript: URL")
        notes_match = re.search(r'<div class="notes">(.*?)</div>', content, re.S)
        if notes_match:
            notes_body = notes_match.group(1)
            if "<!--@release-notes@-->" in notes_body:
                errors.append(f"{rel}: unresolved release-notes sentinel")
            if re.search(r"<\s*script\b", notes_body, re.I):
                errors.append(f"{rel}: unsafe <script> inside release notes")

        stripped = re.sub(r"<(script|style)\b.*?</\1>", "", content, flags=re.S | re.I)
        if re.search(
            rf'(?:^|\s)class=(?:"(?:[^"]*\s)?{other}(?:\s[^"]*)?"|\'(?:[^\']*\s)?{other}(?:\s[^\']*)?\')',
            stripped,
        ):
            errors.append(f"{rel}: leaked opposite-language class {other!r}")
        for ld_match in re.findall(r'<script type="application/ld\+json">(.*?)</script>', content, re.S):
            try:
                json.loads(ld_match)
            except ValueError as exc:
                errors.append(f"{rel}: invalid JSON-LD: {exc}")
        for link in re.findall(r'(?:href|src)="(/[^"#?]*)', stripped):
            local_link = link
            if norm_base:
                if not local_link.startswith(norm_base + "/"):
                    errors.append(f"{rel}: internal link {link} missing base path {norm_base}")
                    continue
                local_link = local_link[len(norm_base) :]
            target = out_dir / local_link.lstrip("/")
            resolved = target / "index.html" if local_link.endswith("/") else target
            if not resolved.is_file():
                errors.append(f"{rel}: broken internal link {link}")
    if errors:
        fail("post-build checks failed:\n  " + "\n  ".join(errors))


def write_sitemap(out_dir: Path, pages: list[dict], base_url: str) -> None:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ]
    for page in pages:
        for lang in LANGS:
            loc = page_url(base_url, page["path"], lang)
            lines.append("  <url>")
            lines.append(f"    <loc>{loc}</loc>")
            lines.append(
                f'    <xhtml:link rel="alternate" hreflang="zh-Hans" href="{page_url(base_url, page["path"], "zh")}"/>'
            )
            lines.append(
                f'    <xhtml:link rel="alternate" hreflang="en" href="{page_url(base_url, page["path"], "en")}"/>'
            )
            lines.append(
                f'    <xhtml:link rel="alternate" hreflang="x-default" href="{page_url(base_url, page["path"], "zh")}"/>'
            )
            lines.append(f"    <lastmod>{page['modified']}</lastmod>")
            lines.append("  </url>")
    lines.append("</urlset>")
    (out_dir / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_site(
    src_dir: Path,
    out_dir: Path,
    raw_releases: list[dict],
    repo: str = DEFAULT_REPO,
    base_url: str = DEFAULT_BASE_URL,
    include_prereleases: bool = True,
) -> dict[str, int | str]:
    releases = normalize_releases(raw_releases, include_prereleases=include_prereleases)
    if not releases:
        fail("no published releases found")
    download_rel = select_download_release(releases)
    archive = download_rel["archive"]
    sha_text = download_rel["sha256"] or "see .sha256 checksum asset"

    context = {
        "repo": repo,
        "download_tag": download_rel["tag"],
        "download_version": download_rel["version"],
        "download_date_zh": format_date(download_rel["date"], "zh"),
        "download_date_en": format_date(download_rel["date"], "en"),
        "download_channel_zh": "测试版" if download_rel["prerelease"] else "正式版",
        "download_channel_en": "Pre-release" if download_rel["prerelease"] else "Stable",
        "download_size_mb": f"{archive['size'] / 1e6:.1f}",
        "download_asset_name": str(archive["name"]),
        "download_asset_url": str(archive["browser_download_url"]),
        "download_sha256": sha_text,
        "download_notes_path": f"/releases/{download_rel['version']}/",
        "download_page_url": download_rel["html_url"],
    }

    partials = {
        name: (src_dir / "_partials" / f"{name}.html").read_text(encoding="utf-8")
        for name in ("header", "footer")
    }
    shared_sources = [src_dir / "_partials", src_dir / "site.css", Path(__file__)]

    page_specs: list[tuple[dict, dict[str, tuple[str, str | None]]]] = []
    for template in sorted(src_dir.rglob("index.html"), key=lambda p: (len(p.parts), p)):
        rel_dir = template.parent.relative_to(src_dir)
        if any(part.startswith("_") for part in rel_dir.parts):
            continue
        path = "/" if not rel_dir.parts else "/" + "/".join(rel_dir.parts) + "/"
        source = template.read_text(encoding="utf-8")
        crumbs: list[tuple[dict[str, str], str]] = []
        if path != "/":
            h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", source, re.S)
            if not h1_match:
                fail(f"{template}: missing <h1>")
            labels = {
                lang: strip_tags(filter_language(h1_match.group(1), lang))
                for lang in LANGS
            }
            crumbs = [(HOME_LABEL, "/"), (labels, path)]
        modified = git_last_modified(ROOT, template, *shared_sources)
        if path in ("/", "/download/"):
            modified = max(modified, download_rel["date"])
        page_specs.append(
            ({"path": path, "crumbs": crumbs, "modified": modified}, {lang: (source, None) for lang in LANGS})
        )

    rel_index_source = build_releases_index_source(releases)
    page_specs.append((
        {
            "path": "/releases/",
            "crumbs": [(HOME_LABEL, "/"), (RELEASES_LABEL, "/releases/")],
            "modified": max(releases[0]["date"], git_last_modified(ROOT, *shared_sources)),
        },
        {lang: (rel_index_source, None) for lang in LANGS},
    ))

    for rel in releases:
        rel_path = f"/releases/{rel['version']}/"
        label = {"zh": rel["tag"], "en": rel["tag"]}
        crumbs = [(HOME_LABEL, "/"), (RELEASES_LABEL, "/releases/"), (label, rel_path)]
        page_specs.append((
            {"path": rel_path, "crumbs": crumbs, "modified": rel["date"]},
            {lang: build_release_detail_source(rel, lang) for lang in LANGS},
        ))

    en_paths = {meta["path"] for meta, _ in page_specs}

    prepare_output_dir(out_dir)
    for asset in sorted(src_dir.rglob("*")):
        rel = asset.relative_to(src_dir)
        if (
            asset.is_dir()
            or any(part.startswith("_") for part in rel.parts)
            or asset.name in ("index.html", "robots.txt")
        ):
            continue
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset, dest)

    robots_base = (
        (src_dir / "robots.txt").read_text(encoding="utf-8").rstrip()
        if (src_dir / "robots.txt").is_file()
        else "User-agent: *\nAllow: /"
    )
    robots_lines = [line for line in robots_base.splitlines() if not line.lower().startswith("sitemap:")]
    robots_lines.append(f"Sitemap: {base_url.rstrip('/')}/sitemap.xml")
    (out_dir / "robots.txt").write_text("\n".join(robots_lines) + "\n", encoding="utf-8")

    rendered_pages = 0
    for meta, sources in page_specs:
        for lang in LANGS:
            rel_sub = meta["path"].lstrip("/")
            dest = (out_dir / rel_sub if lang == "zh" else out_dir / "en" / rel_sub) / "index.html"
            dest.parent.mkdir(parents=True, exist_ok=True)
            template_src, raw_notes = sources[lang]
            html_out = render_page(
                template_src,
                lang,
                meta,
                context,
                partials,
                en_paths,
                base_url,
                raw_notes_html=raw_notes,
            )
            dest.write_text(html_out, encoding="utf-8")
            rendered_pages += 1

    write_sitemap(out_dir, [meta for meta, _ in page_specs], base_url)
    verify_site(out_dir, base_path=site_base_path(base_url))
    return {
        "pages": rendered_pages,
        "routes": len(page_specs),
        "download_tag": download_rel["tag"],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", default=str(DEFAULT_SRC), help="Source template directory (default: site/)")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory (default: out/site)")
    parser.add_argument("--releases-json", help="Read GitHub releases JSON from a local file (offline mode)")
    parser.add_argument("--save-releases", help="Save fetched GitHub releases JSON to this file")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="GitHub repository owner/name")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Canonical site base URL")
    parser.add_argument(
        "--stable-only",
        action="store_true",
        help="Exclude pre-releases from generated release pages",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    src_dir = Path(args.src).resolve()
    if not src_dir.is_dir():
        fail(f"--src {src_dir} does not exist")
    out_dir = validate_output_dir(args.out, src_dir)

    for flag, candidate in (("--releases-json", args.releases_json), ("--save-releases", args.save_releases)):
        if candidate and Path(candidate).resolve().is_relative_to(out_dir):
            fail(f"{flag} {candidate} must be outside --out {out_dir}")

    if args.releases_json:
        try:
            raw = json.loads(Path(args.releases_json).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            fail(f"--releases-json {args.releases_json}: {exc}")
    else:
        raw = fetch_releases(args.repo)

    if args.save_releases:
        Path(args.save_releases).write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = build_site(
        src_dir=src_dir,
        out_dir=out_dir,
        raw_releases=raw,
        repo=args.repo,
        base_url=args.base_url,
        include_prereleases=not args.stable_only,
    )
    print(
        f"build-site: generated {summary['pages']} pages across {summary['routes']} routes "
        f"(download: {summary['download_tag']}) into {out_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
