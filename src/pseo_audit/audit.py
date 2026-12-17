"""Core auditing logic for programmatic-seo-audit.

Zero third-party dependencies: everything here runs on the Python standard
library so the tool works anywhere Python 3.10+ does, including CI runners
with no network access for package installs.
"""

from __future__ import annotations

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path

USER_AGENT = "programmatic-seo-audit/0.1 (+https://github.com/hk3687233-design/programmatic-seo-audit)"

SEVERITY_POINTS = {"error": 10, "warning": 3, "info": 0}


@dataclass
class Finding:
    severity: str  # error | warning | info
    code: str
    page: str
    message: str


@dataclass
class PageResult:
    url: str
    status: int | None = None
    final_url: str | None = None
    title: str | None = None
    description: str | None = None
    canonical: str | None = None
    h1_count: int = 0
    word_count: int = 0
    internal_links: list[str] = field(default_factory=list)
    response_ms: int | None = None
    html_bytes: int = 0
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, code: str, message: str) -> None:
        self.findings.append(Finding(severity, code, self.url, message))


@dataclass
class AuditReport:
    target: str
    mode: str  # url | sitemap | dir
    pages: list[PageResult] = field(default_factory=list)
    site_findings: list[Finding] = field(default_factory=list)

    @property
    def all_findings(self) -> list[Finding]:
        out = list(self.site_findings)
        for page in self.pages:
            out.extend(page.findings)
        return out

    @property
    def score(self) -> int:
        """0-100 score. Deductions are averaged per page so auditing more
        pages does not by itself tank the score."""
        if not self.pages:
            return 0
        deductions = sum(SEVERITY_POINTS[f.severity] for f in self.all_findings)
        per_page = deductions / len(self.pages)
        return max(0, min(100, round(100 - per_page)))

    def summary(self) -> dict:
        findings = self.all_findings
        return {
            "target": self.target,
            "mode": self.mode,
            "pages_audited": len(self.pages),
            "score": self.score,
            "errors": sum(1 for f in findings if f.severity == "error"),
            "warnings": sum(1 for f in findings if f.severity == "warning"),
            "info": sum(1 for f in findings if f.severity == "info"),
        }

    def to_dict(self) -> dict:
        return {
            "summary": self.summary(),
            "site_findings": [asdict(f) for f in self.site_findings],
            "pages": [asdict(p) for p in self.pages],
        }


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.in_title = False
        self.meta: dict[str, str] = {}
        self.og: dict[str, str] = {}
        self.canonical: str | None = None
        self.hreflang: list[tuple[str, str]] = []
        self.h1_count = 0
        self.html_lang: str | None = None
        self.has_viewport = False
        self.images_total = 0
        self.images_missing_alt = 0
        self.links: list[str] = []
        self.json_ld_blocks: list[str] = []
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []
        self._skip_depth = 0  # inside script/style
        self.text_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.html_lang = a.get("lang")
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            name = (a.get("name") or "").lower()
            prop = (a.get("property") or "").lower()
            content = a.get("content") or ""
            if name:
                self.meta[name] = content
                if name == "viewport":
                    self.has_viewport = True
            if prop.startswith("og:"):
                self.og[prop] = content
        elif tag == "link":
            rel = (a.get("rel") or "").lower()
            href = a.get("href") or ""
            if rel == "canonical":
                self.canonical = href
            elif rel == "alternate" and a.get("hreflang"):
                self.hreflang.append((a["hreflang"].lower(), href))
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "img":
            self.images_total += 1
            if not (a.get("alt") or "").strip():
                self.images_missing_alt += 1
        elif tag == "a":
            href = (a.get("href") or "").strip()
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self.links.append(href)
        elif tag == "script":
            self._skip_depth += 1
            if (a.get("type") or "").lower() == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_parts = []
        elif tag == "style":
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            if tag == "script" and self._in_json_ld:
                self.json_ld_blocks.append("".join(self._json_ld_parts))
                self._in_json_ld = False

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if self._in_json_ld:
            self._json_ld_parts.append(data)
        elif self._skip_depth == 0:
            text = data.strip()
            if text:
                self.text_parts.append(text)


def _normalise_url(url: str) -> str:
    """Normalise for comparison: lowercase scheme/host, drop fragment and
    trailing slash (except root), drop default ports."""
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    netloc = host
    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return urllib.parse.urlunsplit((scheme, netloc, path, parts.query, ""))


def audit_html(
    url: str,
    html: str,
    *,
    status: int | None = 200,
    final_url: str | None = None,
    response_ms: int | None = None,
    in_sitemap: bool = False,
    min_words: int = 150,
) -> PageResult:
    """Run all single-page checks against an HTML document."""
    page = PageResult(
        url=url,
        status=status,
        final_url=final_url or url,
        response_ms=response_ms,
        html_bytes=len(html.encode("utf-8", "ignore")),
    )
    parser = _PageParser()
    try:
        parser.feed(html)
    except Exception as exc:  # malformed HTML should be a finding, not a crash
        page.add("warning", "html-parse", f"HTML parser hit an error: {exc}")

    base = page.final_url or url
    page.title = " ".join("".join(parser.title_parts).split()) or None
    page.description = (parser.meta.get("description") or "").strip() or None
    page.canonical = (
        urllib.parse.urljoin(base, parser.canonical) if parser.canonical else None
    )
    page.h1_count = parser.h1_count
    page.word_count = len(" ".join(parser.text_parts).split())

    # Internal links (same host for remote pages; relative for local files)
    page_host = urllib.parse.urlsplit(base).hostname
    internal: list[str] = []
    for href in parser.links:
        absolute = urllib.parse.urljoin(base, href)
        host = urllib.parse.urlsplit(absolute).hostname
        if page_host is None or host == page_host:
            internal.append(_normalise_url(absolute))
    page.internal_links = sorted(set(internal))

    # --- status / transport ---
    if status is not None and status >= 400:
        page.add("error", "http-status", f"Page returned HTTP {status}.")
    if final_url and _normalise_url(final_url) != _normalise_url(url):
        page.add("info", "redirect", f"URL redirects to {final_url}.")
    if base.startswith("http://"):
        page.add("warning", "not-https", "Page is served over plain HTTP.")
    if response_ms is not None and response_ms > 2000:
        page.add("warning", "slow-response", f"HTML took {response_ms} ms to download (>2000 ms).")
    if page.html_bytes > 500_000:
        page.add("warning", "large-html", f"HTML document is {page.html_bytes // 1024} KB (>500 KB).")

    # --- indexability ---
    robots = (parser.meta.get("robots") or "").lower()
    if "noindex" in robots:
        if in_sitemap:
            page.add("error", "noindex-in-sitemap",
                     "Page is listed in the sitemap but has a noindex robots meta tag.")
        else:
            page.add("warning", "noindex", "Page has a noindex robots meta tag.")

    # --- title / description ---
    if not page.title:
        page.add("error", "title-missing", "Page has no <title>.")
    elif len(page.title) < 15:
        page.add("warning", "title-short", f"Title is only {len(page.title)} characters: {page.title!r}")
    elif len(page.title) > 60:
        page.add("warning", "title-long", f"Title is {len(page.title)} characters (>60, likely truncated in search results).")

    if not page.description:
        page.add("warning", "description-missing", "Page has no meta description.")
    elif len(page.description) < 50:
        page.add("warning", "description-short", f"Meta description is only {len(page.description)} characters.")
    elif len(page.description) > 160:
        page.add("warning", "description-long", f"Meta description is {len(page.description)} characters (>160, likely truncated).")

    # --- canonical ---
    if not page.canonical:
        page.add("warning", "canonical-missing", "Page has no canonical link.")
    elif _normalise_url(page.canonical) != _normalise_url(base):
        page.add("warning", "canonical-mismatch",
                 f"Canonical points to {page.canonical}, not to this page.")

    # --- headings / content ---
    if page.h1_count == 0:
        page.add("warning", "h1-missing", "Page has no <h1>.")
    elif page.h1_count > 1:
        page.add("warning", "h1-multiple", f"Page has {page.h1_count} <h1> elements.")
    if page.word_count < min_words:
        page.add("warning", "thin-content",
                 f"Page has about {page.word_count} words of visible text (<{min_words}).")

    # --- document basics ---
    if not parser.html_lang:
        page.add("warning", "lang-missing", "<html> has no lang attribute.")
    if not parser.has_viewport:
        page.add("warning", "viewport-missing", "Page has no viewport meta tag (mobile rendering).")

    # --- social / structured data ---
    for prop in ("og:title", "og:description", "og:image"):
        if prop not in parser.og:
            page.add("info", "og-missing", f"Missing {prop} Open Graph tag.")
    if not parser.json_ld_blocks:
        page.add("info", "schema-missing", "No JSON-LD structured data found.")
    for block in parser.json_ld_blocks:
        try:
            data = json.loads(block)
        except json.JSONDecodeError as exc:
            page.add("error", "schema-invalid", f"JSON-LD block is not valid JSON: {exc.msg}.")
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and "@type" not in item and "@graph" not in item:
                page.add("warning", "schema-no-type", "JSON-LD block has no @type.")

    # --- hreflang ---
    langs = [lang for lang, _ in parser.hreflang]
    if len(langs) != len(set(langs)):
        page.add("warning", "hreflang-duplicate", "Duplicate hreflang values on the page.")
    if langs and "x-default" not in langs:
        page.add("info", "hreflang-no-x-default", "hreflang set has no x-default entry.")

    # --- images / internal linking ---
    if parser.images_missing_alt:
        page.add("warning", "img-alt-missing",
                 f"{parser.images_missing_alt} of {parser.images_total} images have no alt text.")
    if len(page.internal_links) < 3:
        page.add("warning", "few-internal-links",
                 f"Page links to only {len(page.internal_links)} internal pages (<3). "
                 "Programmatic pages need internal links to be discovered and to pass authority.")

    return page


def cross_page_checks(report: AuditReport) -> None:
    """Checks that only make sense across a set of pages: duplicates and
    orphan pages. Mutates the report in place."""
    pages = report.pages
    if len(pages) < 2:
        return

    for attr, code, label in (
        ("title", "title-duplicate", "title"),
        ("description", "description-duplicate", "meta description"),
    ):
        seen: dict[str, list[PageResult]] = {}
        for page in pages:
            value = getattr(page, attr)
            if value:
                seen.setdefault(value.strip().lower(), []).append(page)
        for group in seen.values():
            if len(group) > 1:
                urls = ", ".join(p.url for p in group[:5])
                for page in group:
                    page.add("error", code,
                             f"Duplicate {label} shared by {len(group)} pages: {urls}")

    # Orphans: no other audited page links here (homepage excluded).
    # Compare by path so local build-folder audits (relative page paths,
    # absolute internal links) line up with remote audits.
    def path_key(url: str) -> str:
        path = urllib.parse.urlsplit(url).path or "/"
        return path.rstrip("/") or "/"

    inbound: dict[str, int] = {path_key(p.url): 0 for p in pages}
    for page in pages:
        for link in page.internal_links:
            key = path_key(link)
            if key in inbound and key != path_key(page.url):
                inbound[key] += 1
    for page in pages:
        if path_key(page.url) == "/":
            continue
        if inbound.get(path_key(page.url), 0) == 0:
            page.add("warning", "orphan-page",
                     "No other audited page links to this page. Orphan programmatic "
                     "pages are crawled rarely and rank poorly.")


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------

def fetch(url: str, timeout: int = 20, user_agent: str = USER_AGENT) -> tuple[int, str, str, int]:
    """GET a URL. Returns (status, final_url, body_text, elapsed_ms).

    Retries once without gzip: some CDN/proxy combinations truncate
    compressed responses for non-browser clients.
    """
    try:
        return _fetch_once(url, timeout, user_agent, gzip_ok=True)
    except Exception:
        return _fetch_once(url, timeout, user_agent, gzip_ok=False)


def _fetch_once(url: str, timeout: int, user_agent: str,
                gzip_ok: bool) -> tuple[int, str, str, int]:
    headers = {"User-Agent": user_agent}
    if gzip_ok:
        headers["Accept-Encoding"] = "gzip"
    request = urllib.request.Request(url, headers=headers)
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                raw = response.read()
            except Exception as exc:  # e.g. IncompleteRead behind some CDNs
                raw = getattr(exc, "partial", b"") or b""
                if not raw:
                    raise
            status = response.status
            final_url = response.geturl()
            if response.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception as read_exc:
            raw = getattr(read_exc, "partial", b"") or b""
        status, final_url, charset = exc.code, exc.geturl() or url, "utf-8"
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return status, final_url, raw.decode(charset, "replace"), elapsed_ms


def parse_sitemap(xml_text: str) -> tuple[list[str], list[str]]:
    """Return (page_urls, child_sitemap_urls) from sitemap XML."""
    page_urls: list[str] = []
    child_sitemaps: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        # Fall back to a regex sweep for slightly broken sitemaps.
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml_text)
        return locs, []
    is_index = root.tag.endswith("sitemapindex")
    for loc in root.iter():
        if loc.tag.endswith("loc") and loc.text:
            (child_sitemaps if is_index else page_urls).append(loc.text.strip())
    return page_urls, child_sitemaps


def collect_sitemap_urls(sitemap_url: str, limit: int, timeout: int = 20) -> list[str]:
    urls: list[str] = []
    queue = [sitemap_url]
    seen_sitemaps: set[str] = set()
    while queue and len(urls) < limit:
        current = queue.pop(0)
        if current in seen_sitemaps:
            continue
        seen_sitemaps.add(current)
        _, _, body, _ = fetch(current, timeout=timeout)
        pages, children = parse_sitemap(body)
        urls.extend(pages)
        queue.extend(children)
    return urls[:limit]


def check_robots(origin: str, timeout: int = 20) -> list[Finding]:
    """origin like https://example.com"""
    findings: list[Finding] = []
    robots_url = origin.rstrip("/") + "/robots.txt"
    try:
        status, _, body, _ = fetch(robots_url, timeout=timeout)
    except Exception as exc:
        return [Finding("warning", "robots-unreachable", robots_url,
                        f"Could not fetch robots.txt: {exc}")]
    if status >= 400:
        findings.append(Finding("warning", "robots-missing", robots_url,
                                f"robots.txt returned HTTP {status}."))
        return findings
    if not re.search(r"(?im)^\s*sitemap\s*:", body):
        findings.append(Finding(
            "warning", "robots-no-sitemap", robots_url,
            "robots.txt does not declare a Sitemap: URL, so crawlers must guess it."))
    if re.search(r"(?im)^\s*user-agent\s*:\s*\*\s*$.*?^\s*disallow\s*:\s*/\s*$",
                 body, re.DOTALL):
        findings.append(Finding(
            "error", "robots-blocks-all", robots_url,
            "robots.txt appears to disallow the whole site for all crawlers."))
    return findings


# --------------------------------------------------------------------------
# Top-level audit modes
# --------------------------------------------------------------------------

def audit_url(url: str, *, timeout: int = 20, min_words: int = 150) -> AuditReport:
    report = AuditReport(target=url, mode="url")
    status, final_url, body, elapsed = fetch(url, timeout=timeout)
    report.pages.append(audit_html(
        url, body, status=status, final_url=final_url,
        response_ms=elapsed, min_words=min_words))
    parts = urllib.parse.urlsplit(final_url)
    report.site_findings.extend(
        check_robots(f"{parts.scheme}://{parts.netloc}", timeout=timeout))
    return report


def audit_sitemap(sitemap_url: str, *, limit: int = 50, timeout: int = 20,
                  min_words: int = 150) -> AuditReport:
    report = AuditReport(target=sitemap_url, mode="sitemap")
    urls = collect_sitemap_urls(sitemap_url, limit=limit, timeout=timeout)
    if not urls:
        report.site_findings.append(Finding(
            "error", "sitemap-empty", sitemap_url,
            "No page URLs found in the sitemap (or it could not be fetched)."))
        return report
    for url in urls:
        try:
            status, final_url, body, elapsed = fetch(url, timeout=timeout)
            report.pages.append(audit_html(
                url, body, status=status, final_url=final_url,
                response_ms=elapsed, in_sitemap=True, min_words=min_words))
        except Exception as exc:
            page = PageResult(url=url)
            page.add("error", "fetch-failed", f"Could not fetch page: {exc}")
            report.pages.append(page)
    parts = urllib.parse.urlsplit(sitemap_url)
    report.site_findings.extend(
        check_robots(f"{parts.scheme}://{parts.netloc}", timeout=timeout))
    cross_page_checks(report)
    return report


def audit_dir(directory: str | Path, *, limit: int = 500,
              min_words: int = 150) -> AuditReport:
    """Audit a local static-site build folder (e.g. Astro/Next/Hugo dist/)
    before deploying. No network needed."""
    root = Path(directory)
    report = AuditReport(target=str(root), mode="dir")
    html_files = sorted(root.rglob("*.html"))[:limit]
    if not html_files:
        report.site_findings.append(Finding(
            "error", "dir-empty", str(root), "No .html files found in the directory."))
        return report
    for path in html_files:
        relative = "/" + path.relative_to(root).as_posix()
        if relative.endswith("/index.html"):
            relative = relative[: -len("index.html")]
        html = path.read_text(encoding="utf-8", errors="replace")
        page = audit_html(f"https://example.com{relative}", html,
                          status=200, min_words=min_words)
        page.url = relative
        for finding in page.findings:
            finding.page = relative
        report.pages.append(page)
    if not (root / "robots.txt").exists():
        report.site_findings.append(Finding(
            "warning", "robots-missing", str(root / "robots.txt"),
            "Build folder has no robots.txt."))
    else:
        body = (root / "robots.txt").read_text(encoding="utf-8", errors="replace")
        if not re.search(r"(?im)^\s*sitemap\s*:", body):
            report.site_findings.append(Finding(
                "warning", "robots-no-sitemap", str(root / "robots.txt"),
                "robots.txt does not declare a Sitemap: URL."))
    if not any((root / name).exists()
               for name in ("sitemap.xml", "sitemap-index.xml", "sitemap_index.xml")):
        report.site_findings.append(Finding(
            "warning", "sitemap-missing", str(root),
            "Build folder has no sitemap.xml / sitemap-index.xml."))
    cross_page_checks(report)
    return report
