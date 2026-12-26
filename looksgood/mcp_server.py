"""looksgood as an MCP server, so a coding agent can check its own work and fix it.

    looksgood mcp

The loop it is made for: the agent builds or changes a page, calls check_site, looks at the close-ups
with show_issue, fixes the code, then calls recheck until the score is clean.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import threading
from typing import Any, Literal, Optional

from . import __version__

Viewport = Literal["phone", "tablet", "desktop"]

INSTRUCTIONS = """\
looksgood opens a web page in a real browser on phone, tablet and desktop sizes and measures what is broken:
sideways scrolling, elements sticking out of the screen, text on top of text, cut-off text, low contrast,
tiny text, tap targets that are too small, broken images and links, missing names and alt text,
right-to-left pages laid out left-to-right, and failed requests.

Use it after you build or change a page, before you tell the user it looks good:
1. check_site(url) - works with http(s) addresses, localhost dev servers and local .html files.
2. show_issue(id) - see a close-up screenshot of an issue; each issue has a CSS selector and HTML snippet
   to find it in the source.
3. Fix the code, then recheck() - it reports what got fixed, what is still there, and anything new.
Repeat until there are no errors. Don't claim the page is fixed without a recheck that shows it.
"""


class Session:
    def __init__(self, out_root: str | None = None):
        self.out_root = out_root or os.path.join(tempfile.gettempdir(), "looksgood")
        self.last: dict | None = None
        self.args: dict | None = None
        self.report = None
        self.lock = threading.Lock()

    def _out(self, url: str) -> str:
        return os.path.join(self.out_root, hashlib.sha1(url.encode()).hexdigest()[:10])

    def run(self, url: str, pages: int, viewports: list | None, check_links: bool, before: dict | None,
            options: dict | None = None) -> dict:
        from .engine import check, normalize_url
        from .report import write

        url = normalize_url(url)
        with self.lock:
            options = options or {}
            report = check(url, out_dir=self._out(url), viewports=viewports, pages=pages, links=check_links,
                           **options)
            data = write(report, before)
            self.report, self.last = report, data
            self.args = {"url": url, "pages": pages, "viewports": viewports, "check_links": check_links,
                         "options": options}
        return self.brief(data)

    @staticmethod
    def brief(data: dict, only: list | None = None) -> dict:
        issues = [{
            "id": i["id"], "severity": i["severity"], "rule": i["rule"], "message": i["message"],
            "selector": i["selector"], "snippet": i["snippet"], "text": i["text"] or None,
            "viewports": i["viewports"], "page": i["page"], "closeups": list(i["shots"].values()),
            "count": i["count"], "other_places": [pl["selector"] for pl in i["places"][1:8]],
        } for i in data["issues"] if only is None or i["id"] in only]
        out = {"summary": data["summary"], "issues": issues}
        if "compare" in data:
            out["changes"] = data["compare"]
        if not issues and only is None:
            out["note"] = "No problems found on these screen sizes."
        return out

    def issue(self, issue_id: int) -> tuple[dict, list[str]]:
        if not self.last:
            raise ValueError("Run check_site first.")
        for i in self.last["issues"]:
            if i["id"] == issue_id:
                return i, list(i["shots"].values())
        raise ValueError(f"No issue {issue_id}. Issues go from 1 to {len(self.last['issues'])}.")


def _image(path: str, max_side: int = 1400):
    from mcp.server.mcpserver.utilities.types import Image as McpImage
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        if max(im.size) > max_side:
            scale = max_side / max(im.size)
            im = im.resize((round(im.width * scale), round(im.height * scale)))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
    return McpImage(data=buf.getvalue(), format="jpeg")


def build_server(session: Session):
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    server = MCPServer("looksgood", title="looksgood", version=__version__, instructions=INSTRUCTIONS,
                       website_url="https://github.com/mohammadabulebda00/looksgood")
    reads = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

    def guard(fn, *args):
        try:
            return fn(*args)
        except ValueError as error:
            raise ToolError(str(error)) from None
        except RuntimeError as error:  # e.g. no browser installed
            raise ToolError(str(error)) from None

    @server.tool(annotations=reads)
    def check_site(url: str, pages: int = 1, viewports: Optional[list[Viewport]] = None,
                   check_links: bool = True, dark: bool = False, wait_for: Optional[str] = None,
                   ignore: Optional[list[str]] = None) -> dict[str, Any]:
        """Open a page in a real browser on phone, tablet and desktop and list what looks or works broken:
        sideways scroll, elements off screen, overlapping or cut-off text, low contrast, small text and tap
        targets, broken images/links, missing names/alt, RTL mistakes, failed requests and JS errors.
        Each issue has a CSS selector and HTML snippet to find it in the code, and close-up screenshots.

        Args:
            url: https address, localhost:PORT (your dev server), or a path to an .html file
            pages: follow links on the same site and check up to this many pages (1-30)
            viewports: any of phone (390px), tablet (820px), desktop (1440px); default all three
            check_links: also check that links work
            dark: check the dark colour scheme
            wait_for: CSS selector to wait for first, for content that loads after the page (SPAs)
            ignore: rules to skip, 'rule' or 'rule:part-of-selector'
        """
        return guard(session.run, url, max(1, min(int(pages), 30)), list(viewports) if viewports else None,
                     check_links, None, {"dark": dark, "wait_for": wait_for, "ignore": ignore})

    @server.tool(annotations=reads)
    def show_issue(id: int) -> list:
        """See an issue from the last check: its details and close-up screenshots with the problem boxed and
        numbered, on each screen size where it shows.

        Args:
            id: the issue number from check_site or recheck
        """
        issue, shots = guard(session.issue, int(id))
        text = (f"#{issue['id']} {issue['severity']} · {issue['rule']} · {', '.join(issue['viewports'])}\n"
                f"{issue['message']}\nselector: {issue['selector']}\nsnippet: {issue['snippet']}\npage: {issue['page']}")
        return [text] + [_image(p) for p in shots[:3]] if shots else [text + "\n(no screenshot: page-level issue)"]

    @server.tool(annotations=reads)
    def show_page(viewport: Viewport = "phone", page: int = 1) -> list:
        """See the whole page from the last check as a screenshot, with every issue boxed and numbered.

        Args:
            viewport: phone, tablet or desktop
            page: which page, when check_site followed links (1 = the first)
        """
        if not session.report:
            raise ToolError("Run check_site first.")
        pages = session.report.pages
        if not 1 <= page <= len(pages):
            raise ToolError(f"Page goes from 1 to {len(pages)}.")
        for shot in session.report.screenshots:
            if shot.page == pages[page - 1] and shot.viewport == viewport:
                return [f"{viewport} · {shot.page}", _image(shot.path, max_side=1800)]
        raise ToolError(f"No {viewport} screenshot. Checked: {', '.join(session.report.viewports)}")

    @server.tool(annotations=reads)
    def recheck() -> dict[str, Any]:
        """Run the last check again after you changed the code. Reports what got fixed, what is still there
        and what is new, then lists the issues that remain."""
        if not session.args:
            raise ToolError("Run check_site first.")
        a = session.args
        return guard(session.run, a["url"], a["pages"], a["viewports"], a["check_links"], session.last, a["options"])

    return server


def main(argv: list[str] | None = None) -> int:
    session = Session()
    build_server(session).run("stdio")
    return 0
