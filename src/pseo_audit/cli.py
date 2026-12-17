"""Command-line interface.

Examples:
    pseo-audit https://example.com/tools/currency-converter/
    pseo-audit --sitemap https://example.com/sitemap.xml --limit 100
    pseo-audit --dir dist --format markdown --output seo-report.md
    pseo-audit --dir dist --fail-under 80        # CI gate
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .audit import audit_dir, audit_sitemap, audit_url
from .report import RENDERERS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pseo-audit",
        description="Audit programmatic / tool-site pages for the SEO issues "
                    "that quietly kill indexing: duplicate titles, noindex "
                    "pages in the sitemap, orphan pages, thin content, "
                    "broken canonicals and more. Zero dependencies.",
    )
    parser.add_argument("url", nargs="?", help="Single page URL to audit")
    parser.add_argument("--sitemap", metavar="URL",
                        help="Audit pages listed in a sitemap (or sitemap index)")
    parser.add_argument("--dir", metavar="PATH",
                        help="Audit a local static-site build folder (e.g. dist/)")
    parser.add_argument("--limit", type=int, default=50,
                        help="Max pages to audit in sitemap/dir mode (default 50)")
    parser.add_argument("--min-words", type=int, default=150,
                        help="Visible-word threshold for the thin-content check (default 150)")
    parser.add_argument("--timeout", type=int, default=20,
                        help="Per-request timeout in seconds (default 20)")
    parser.add_argument("--format", choices=sorted(RENDERERS), default="text",
                        help="Report format (default text)")
    parser.add_argument("--output", metavar="PATH",
                        help="Write the report to a file instead of stdout")
    parser.add_argument("--fail-under", type=int, metavar="SCORE",
                        help="Exit with code 1 if the score is below SCORE (CI gate)")
    parser.add_argument("--version", action="version",
                        version=f"programmatic-seo-audit {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    modes = [bool(args.url), bool(args.sitemap), bool(args.dir)]
    if sum(modes) != 1:
        print("error: give exactly one of a page URL, --sitemap URL, or --dir PATH",
              file=sys.stderr)
        return 2

    try:
        if args.url:
            report = audit_url(args.url, timeout=args.timeout, min_words=args.min_words)
        elif args.sitemap:
            report = audit_sitemap(args.sitemap, limit=args.limit,
                                   timeout=args.timeout, min_words=args.min_words)
        else:
            report = audit_dir(args.dir, limit=args.limit, min_words=args.min_words)
    except Exception as exc:
        print(f"error: audit failed: {exc}", file=sys.stderr)
        return 2

    rendered = RENDERERS[args.format](report)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
        print(f"Report written to {args.output} "
              f"(score {report.score}/100, {len(report.pages)} pages)")
    else:
        print(rendered)

    if args.fail_under is not None and report.score < args.fail_under:
        print(f"Score {report.score} is below the required {args.fail_under}.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
