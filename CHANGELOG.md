# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-17

### Added
- Single-page, sitemap (with sitemap-index support), and local build-folder
  (`--dir`) audit modes.
- Per-page checks: HTTP status/redirects/HTTPS, noindex (error when the page
  is in the sitemap), title and meta-description length, canonical presence
  and self-reference, H1 count, thin content, `lang`/viewport, Open Graph,
  JSON-LD validity, hreflang duplicates and `x-default`, image alt coverage,
  minimum internal links.
- Cross-page checks: duplicate titles/descriptions, orphan pages.
- Site checks: `robots.txt` presence, `Sitemap:` declaration, whole-site
  disallow detection, sitemap file presence in build folders.
- Text, JSON, and Markdown reports; `--fail-under` CI gate; 0–100 score.
- Zero third-party dependencies (Python 3.10+ standard library only).
