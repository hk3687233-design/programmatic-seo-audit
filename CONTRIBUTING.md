# Contributing

Thanks for helping make programmatic sites easier to keep indexable.

## Ground rules

- **Zero dependencies.** The tool must keep running on the Python standard
  library alone. If a check seems to need a library, open an issue first.
- **Every check needs a test** and a stable, kebab-case check code.
- **No false-positive factories.** A check that fires on most healthy sites
  will be turned off or removed. When in doubt, make it `info`, not `warning`.

## Development

```bash
git clone https://github.com/hk3687233-design/programmatic-seo-audit.git
cd programmatic-seo-audit
python3 -m pytest tests/ -q        # or: PYTHONPATH=src python3 -m pytest tests/ -q
PYTHONPATH=src python3 -m pseo_audit --dir examples/sample-site
```

## Pull requests

1. One check or fix per PR, with tests.
2. Update the README check table and `CHANGELOG.md` (Unreleased section).
3. Describe the real-world failure the check catches — a screenshot or a
   (redacted) example URL helps a lot.

## Reporting bugs

Use the bug-report issue template. Include the command you ran, the report
output, and — if the site is public — the URL, so the issue can be reproduced.
