"""looksgood: check a website on phone, tablet and desktop, and show what's broken.

    looksgood https://example.com              check one page, write looksgood-report/report.html
    looksgood localhost:3000 --pages 10         follow links and check up to 10 pages
    looksgood ./dist/index.html --json          print the issues as JSON (for scripts and agents)
    looksgood URL --compare looksgood-report/report.json   show what got fixed since last time
    looksgood URL --dark --wait-for "#app .card"  check dark mode, after the content has loaded
    looksgood URL --ignore small-text --ignore "low-contrast:.footer"
    looksgood mcp                               run as an MCP server for Claude Code, Codex, Cursor...
    looksgood ui                                open the app in your browser
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["mcp"]:
        from .mcp_server import main as mcp_main

        return mcp_main(argv[1:])
    if argv[:1] == ["ui"] or not argv:
        from .ui import main as ui_main

        return ui_main(argv[1:])

    parser = argparse.ArgumentParser(prog="looksgood", description="Check a website on phone, tablet and desktop.")
    parser.add_argument("url", help="a web address, localhost:PORT, or an .html file")
    parser.add_argument("--pages", type=int, default=1, help="follow links on the same site, up to this many pages")
    parser.add_argument("--viewports", default="phone,tablet,desktop", help="phone,tablet,desktop (any of them)")
    parser.add_argument("--out", default="looksgood-report", help="report folder (default: looksgood-report)")
    parser.add_argument("--no-links", action="store_true", help="don't check that links work")
    parser.add_argument("--pdf", action="store_true", help="save a printable report.pdf")
    parser.add_argument("--history", action="store_true", help="archive screenshots and compare with the last run")
    parser.add_argument("--compare", metavar="REPORT_JSON", help="an earlier report.json, to see what changed")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--dark", action="store_true", help="check the dark colour scheme")
    parser.add_argument("--wait-for", metavar="SELECTOR", help="wait for this CSS selector before measuring")
    parser.add_argument("--delay", type=float, default=0, help="extra seconds to wait after the page loads")
    parser.add_argument("--ignore", action="append", default=[], metavar="RULE[:SELECTOR]",
                        help="skip a rule, or a rule on selectors containing this text (repeatable)")
    parser.add_argument("--header", action="append", default=[], metavar="'Name: value'",
                        help="extra HTTP header, e.g. for a protected preview (repeatable)")
    parser.add_argument("--auth", metavar="STATE_JSON", help="Playwright storage state, for pages behind a login")
    parser.add_argument("--open", action="store_true", help="open the report in the browser")
    parser.add_argument("--fail-on", choices=["error", "warning", "never"], default="error",
                        help="exit with 1 when issues of this level are found (default: error)")
    parser.add_argument("--version", action="version", version=f"looksgood {__import__('looksgood').__version__}")
    args = parser.parse_args(argv)

    from .engine import check, load
    from .report import write

    before = None
    compare_path = args.compare
    if compare_path:
        before = load(compare_path)  # read now: the new report may overwrite this file
    headers = dict((name.strip(), value.strip()) for name, _, value in (h.partition(":") for h in args.header))
    try:
        report = check(args.url, out_dir=args.out, viewports=[v.strip() for v in args.viewports.split(",")],
                       pages=args.pages, links=not args.no_links, dark=args.dark, wait_for=args.wait_for,
                       delay=args.delay, ignore=args.ignore, headers=headers or None, storage_state=args.auth,
                       progress=None if args.json else (lambda m: print(f"· {m}", file=sys.stderr)))
    except (ValueError, RuntimeError, OSError) as error:
        print(f"looksgood: {error}", file=sys.stderr)
        return 2
    data = write(report, before)
    if args.pdf or args.history:
        from .report import export
        export(report, args.pdf, args.history)
    s = data["summary"]
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print(f"\nScore {s['score']}/100 · {s['errors']} errors · {s['warnings']} warnings · {len(s['pages'])} page(s)")
        for issue in report.issues:
            where = f"  [{issue.selector}]" if issue.selector else ""
            print(f"  {issue.id:>3}. {issue.severity:<7} {issue.message}{where}  ({', '.join(issue.viewports)})")
        if data.get("compare"):
            c = data["compare"]
            print(f"\nSince last report: {len(c['fixed'])} fixed, {len(c['remaining'])} still there, {len(c['new'])} new.")
        print(f"\nReport: {os.path.join(report.out_dir, 'report.html')}")
    if args.open:
        webbrowser.open(Path(report.out_dir, "report.html").as_uri())
    if args.fail_on == "never":
        return 0
    bad = s["errors"] + (s["warnings"] if args.fail_on == "warning" else 0)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
