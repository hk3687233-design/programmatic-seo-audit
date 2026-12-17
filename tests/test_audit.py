import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pseo_audit.audit import (  # noqa: E402
    AuditReport,
    audit_dir,
    audit_html,
    cross_page_checks,
    parse_sitemap,
)
from pseo_audit.report import render_json, render_markdown, render_text  # noqa: E402

WORDS = " ".join(["useful"] * 200)

GOOD_PAGE = f"""<!DOCTYPE html>
<html lang="en"><head>
<title>Currency Converter — Free Online Tool</title>
<meta name="description" content="Convert currencies instantly with live mid-market rates, historical charts and a clean interface that works on any device, free.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="https://example.com/tools/currency/">
<meta property="og:title" content="Currency Converter">
<meta property="og:description" content="Convert currencies instantly.">
<meta property="og:image" content="https://example.com/og.png">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"WebApplication","name":"Currency Converter"}}</script>
</head><body>
<h1>Currency Converter</h1>
<p>{WORDS}</p>
<img src="/a.png" alt="Converter interface">
<a href="/tools/">All tools</a> <a href="/tools/tax/">Tax calculator</a>
<a href="/about/">About</a> <a href="https://other.example/x">External</a>
</body></html>"""

BAD_PAGE = """<!DOCTYPE html>
<html><head><title>Hi</title>
<meta name="robots" content="noindex">
<script type="application/ld+json">{not json</script>
</head><body><p>tiny</p><img src="/x.png"></body></html>"""


def codes(page):
    return {f.code for f in page.findings}


def test_good_page_has_no_errors_or_warnings():
    page = audit_html("https://example.com/tools/currency/", GOOD_PAGE)
    assert [f for f in page.findings if f.severity in ("error", "warning")] == []
    assert page.title.startswith("Currency Converter")
    assert len(page.internal_links) == 3


def test_bad_page_catches_the_classics():
    page = audit_html("https://example.com/bad/", BAD_PAGE, in_sitemap=True)
    found = codes(page)
    assert "noindex-in-sitemap" in found
    assert "title-short" in found
    assert "description-missing" in found
    assert "canonical-missing" in found
    assert "h1-missing" in found
    assert "thin-content" in found
    assert "lang-missing" in found
    assert "viewport-missing" in found
    assert "schema-invalid" in found
    assert "img-alt-missing" in found
    assert "few-internal-links" in found


def test_canonical_mismatch():
    html = GOOD_PAGE.replace(
        "https://example.com/tools/currency/", "https://example.com/staging/currency/")
    page = audit_html("https://example.com/tools/currency/", html)
    assert "canonical-mismatch" in codes(page)


def test_duplicate_titles_and_orphans():
    report = AuditReport(target="test", mode="sitemap")
    for slug in ("a", "b"):
        report.pages.append(
            audit_html(f"https://example.com/tools/{slug}/", GOOD_PAGE))
    cross_page_checks(report)
    for page in report.pages:
        assert "title-duplicate" in codes(page)
        assert "description-duplicate" in codes(page)
        assert "orphan-page" in codes(page)


def test_parse_sitemap_and_index():
    sitemap = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/</loc></url>
      <url><loc>https://example.com/tools/</loc></url>
    </urlset>"""
    pages, children = parse_sitemap(sitemap)
    assert pages == ["https://example.com/", "https://example.com/tools/"]
    assert children == []

    index = """<?xml version="1.0"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/sitemap-1.xml</loc></sitemap>
    </sitemapindex>"""
    pages, children = parse_sitemap(index)
    assert pages == []
    assert children == ["https://example.com/sitemap-1.xml"]


def test_audit_dir(tmp_path):
    home = (GOOD_PAGE
            .replace("Currency Converter — Free Online Tool",
                     "Free Online Tools — Converters and Calculators")
            .replace("Convert currencies instantly with live mid-market rates, "
                     "historical charts and a clean interface that works on "
                     "any device, free.",
                     "Free online converters and calculators that run in "
                     "your browser: fast, private, and usable on any device "
                     "without sign-up.")
            .replace("https://example.com/tools/currency/",
                     "https://example.com/"))
    (tmp_path / "index.html").write_text(home, encoding="utf-8")
    tools = tmp_path / "tools" / "currency"
    tools.mkdir(parents=True)
    (tools / "index.html").write_text(GOOD_PAGE, encoding="utf-8")
    (tmp_path / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n",
        encoding="utf-8")
    (tmp_path / "sitemap.xml").write_text("<urlset></urlset>", encoding="utf-8")

    report = audit_dir(tmp_path)
    assert len(report.pages) == 2
    assert report.score > 80
    assert "robots-missing" not in {f.code for f in report.site_findings}


def test_reports_render():
    report = AuditReport(target="https://example.com/bad/", mode="url")
    report.pages.append(audit_html("https://example.com/bad/", BAD_PAGE))
    assert "Score:" in render_text(report)
    assert '"score"' in render_json(report)
    assert "| Severity |" in render_markdown(report)
    assert report.score < 100
