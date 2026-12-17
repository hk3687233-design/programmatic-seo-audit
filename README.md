# programmatic-seo-audit

**Catch the SEO issues that quietly kill indexing on programmatic and tool sites — before Google does.**

If you generate hundreds or thousands of pages from templates (tool pages,
calculators, converters, directory listings, location pages), the failures
that hurt you are rarely dramatic. They are quiet ones:

- 400 pages sharing the same `<title>` because a template variable was empty
- pages listed in your sitemap that also carry `noindex`
- orphan pages nothing links to, so crawlers rarely visit them
- canonicals pointing at a staging domain after a migration
- thin template pages with 40 words and no internal links
- invalid JSON-LD that silently drops your rich results

`pseo-audit` checks for exactly these, across a whole sitemap or a local
build folder, and gives you a score plus a fix list. It is written in pure
Python (standard library only), so it runs anywhere — your laptop, a CI
runner, a cheap VPS — with nothing to install and no API keys.

## Install

```bash
pip install git+https://github.com/hk3687233-design/programmatic-seo-audit.git
```

(PyPI release coming soon.)

Or run it straight from a clone, no install needed:

```bash
git clone https://github.com/hk3687233-design/programmatic-seo-audit.git
cd programmatic-seo-audit
PYTHONPATH=src python3 -m pseo_audit --help
```

## Usage

Audit one page:

```bash
pseo-audit https://example.com/tools/currency-converter/
```

Audit the first 100 pages in a sitemap (sitemap indexes are followed):

```bash
pseo-audit --sitemap https://example.com/sitemap.xml --limit 100
```

Audit a local static-site build **before deploying** (Astro, Next.js, Hugo,
Eleventy — anything that outputs HTML):

```bash
pseo-audit --dir dist
```

Use it as a CI gate so a template bug never ships to 5,000 pages:

```bash
pseo-audit --dir dist --fail-under 80
```

Markdown report for a pull request, or JSON for your own tooling:

```bash
pseo-audit --sitemap https://example.com/sitemap.xml --format markdown --output seo-report.md
pseo-audit --dir dist --format json --output seo-report.json
```

## What it checks

Per page:

| Check | Why it matters |
|---|---|
| HTTP status, redirects, HTTPS, slow/large HTML | Crawlers give up on broken or bloated pages |
| `noindex` (error if the page is in your sitemap) | The classic self-own: asking Google to index and not index the same URL |
| Title present, 15–60 chars | Empty template variables produce missing or truncated titles |
| Meta description present, 50–160 chars | Your search-result ad copy |
| Canonical present and self-referencing | Staging/preview canonicals de-index real pages |
| Exactly one `<h1>`, visible word count (`--min-words`) | Thin template pages get filtered as low value |
| `lang`, viewport meta | Mobile-first indexing basics |
| Open Graph tags | How your pages look when shared |
| JSON-LD present and valid, with `@type` | Broken schema = no rich results |
| hreflang duplicates, missing `x-default` | Multilingual programmatic sites break here first |
| Image `alt` coverage | Accessibility and image search |
| At least 3 internal links out | Programmatic pages need internal links to be discovered |

Across the whole set (sitemap / `--dir` mode):

| Check | Why it matters |
|---|---|
| Duplicate titles and meta descriptions | The #1 programmatic SEO failure |
| Orphan pages (nothing audited links to them) | Orphans are crawled rarely and rank poorly |
| `robots.txt` exists and declares `Sitemap:` | So crawlers find your sitemap without guessing |
| `robots.txt` does not block the whole site | It happens. Usually after a migration. |
| Sitemap file present in the build folder | Pre-deploy sanity |

Every finding has a severity (`error` / `warning` / `info`), a stable check
code (e.g. `noindex-in-sitemap`) you can grep or track over time, and a
plain-language explanation. The 0–100 score averages deductions per page, so
auditing more pages does not by itself tank your score.

## Use it in GitHub Actions

```yaml
- name: SEO audit
  run: |
    pip install programmatic-seo-audit
    pseo-audit --dir dist --fail-under 80 --format markdown --output seo-report.md
```

## Python API

```python
from pseo_audit import audit_sitemap

report = audit_sitemap("https://example.com/sitemap.xml", limit=100)
print(report.score)
for finding in report.all_findings:
    print(finding.severity, finding.code, finding.page, finding.message)
```

## Roadmap

- [ ] Click-depth analysis from the homepage (flag pages deeper than 3 clicks)
- [ ] Broken internal-link detection
- [ ] Hreflang reciprocity checks across language versions
- [ ] Baseline files: fail CI only on *new* issues
- [ ] `--concurrency` for large sitemaps
- [ ] Config file for per-site thresholds and ignored checks

Ideas and bug reports are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Why this exists

I run a portfolio of free tool sites with thousands of generated pages
(converters, calculators, utilities in several languages). Every indexing
problem I have actually hit in production was one of the quiet template bugs
above, and the big SEO suites are priced for agencies, not for indie site
builders. This is the checker I wanted in my own deploy pipeline, open
sourced so other programmatic-site builders can use and improve it.

## License

[MIT](LICENSE) — use it anywhere, including commercially.
