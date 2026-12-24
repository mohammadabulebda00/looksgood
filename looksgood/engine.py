"""Open pages in a real browser at several screen sizes, run the checks, and collect the evidence."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Callable
from urllib.parse import urldefrag, urljoin, urlparse

CHECKS_JS = open(os.path.join(os.path.dirname(__file__), "checks.js"), encoding="utf-8").read()

VIEWPORTS = {
    "phone": {"width": 390, "height": 844, "mobile": True},
    "tablet": {"width": 820, "height": 1180, "mobile": True},
    "desktop": {"width": 1440, "height": 900, "mobile": False},
}
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36")
MAX_SHOT_HEIGHT = 12000
SEVERITY_WEIGHT = {"error": 6, "warning": 2}

RULES = {
    "horizontal-scroll": "Page scrolls sideways",
    "overflowing-element": "Element sticks out of the screen",
    "overlapping-text": "Text on top of text",
    "clipped-text": "Text cut off",
    "low-contrast": "Text hard to read (contrast)",
    "small-text": "Text too small",
    "small-tap-target": "Button or link too small to tap",
    "missing-name": "Control without a name",
    "broken-image": "Image does not load",
    "missing-alt": "Image without alt text",
    "heavy-image": "Heavy image",
    "oversized-image": "Image much larger than shown",
    "rtl-missing": "Right-to-left text laid out left-to-right",
    "missing-viewport": "No mobile viewport",
    "missing-lang": "No page language",
    "broken-link": "Broken link",
    "broken-anchor": "Link to a missing section",
    "failed-request": "File failed to load",
    "console-error": "JavaScript error",
}


@dataclass
class Issue:
    id: int
    page: str
    rule: str
    severity: str
    message: str
    selector: str | None
    snippet: str | None
    text: str
    viewports: list
    rects: dict
    details: dict
    shots: dict = field(default_factory=dict)
    group: str = ""
    count: int = 1
    places: list = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.page}|{self.rule}|{self.group}"


@dataclass
class PageShot:
    page: str
    viewport: str
    path: str
    width: int
    height: int


@dataclass
class Report:
    url: str
    started: float
    seconds: float = 0
    pages: list = field(default_factory=list)
    viewports: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    screenshots: list = field(default_factory=list)
    score: int = 100
    out_dir: str = ""

    def summary(self) -> dict:
        errors = sum(1 for i in self.issues if i.severity == "error")
        warnings = sum(1 for i in self.issues if i.severity == "warning")
        by_rule: dict = {}
        for i in self.issues:
            by_rule[i.rule] = by_rule.get(i.rule, 0) + 1
        return {"url": self.url, "score": self.score, "errors": errors, "warnings": warnings,
                "pages": self.pages, "viewports": self.viewports, "by_rule": by_rule,
                "seconds": round(self.seconds, 1), "report": os.path.join(self.out_dir, "report.html")}

    def to_json(self) -> dict:
        return {"summary": self.summary(), "issues": [dict(asdict(i), key=i.key) for i in self.issues],
                "screenshots": [asdict(s) for s in self.screenshots]}


def launch(playwright):
    """Use the Chrome or Edge already installed on the computer, so nothing has to be downloaded."""
    errors = []
    for channel in ("chrome", "msedge", None):
        try:
            return playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
        except Exception as error:  # noqa: BLE001 - try the next browser
            errors.append(f"{channel or 'bundled chromium'}: {str(error).splitlines()[0]}")
    raise RuntimeError("No browser found. Install Google Chrome or Microsoft Edge, or run "
                       "'python -m playwright install chromium'.\n" + "\n".join(errors))


def normalize_url(url: str) -> str:
    url = url.strip()
    if os.path.exists(url):
        return "file:///" + os.path.abspath(url).replace("\\", "/").lstrip("/")
    if not re.match(r"^[a-z]+://", url, re.I):
        url = ("http://" if re.match(r"^(localhost|127\.|\[::1\])", url) else "https://") + url
    return url


def _same_site(a: str, b: str) -> bool:
    pa, pb = urlparse(a), urlparse(b)
    return pa.scheme == pb.scheme and pa.netloc == pb.netloc


def check(url: str, out_dir: str = "looksgood-report", viewports: list | None = None, pages: int = 1,
          links: bool = True, max_links: int = 60, progress: Callable[[str], None] | None = None) -> Report:
    from playwright.sync_api import sync_playwright

    say = progress or (lambda message: None)
    url = normalize_url(url)
    viewports = [v for v in (viewports or list(VIEWPORTS)) if v in VIEWPORTS] or list(VIEWPORTS)
    shots_dir = os.path.join(out_dir, "shots")
    os.makedirs(shots_dir, exist_ok=True)
    for name in os.listdir(shots_dir):
        if name.endswith(".png"):
            os.remove(os.path.join(shots_dir, name))
    report = Report(url=url, started=time.time(), viewports=viewports, out_dir=os.path.abspath(out_dir))
    raw: list[dict] = []

    with sync_playwright() as p:
        browser = launch(p)
        try:
            queue, seen = [url], {urldefrag(url)[0]}
            while queue and len(report.pages) < max(1, pages):
                page_url = queue.pop(0)
                report.pages.append(page_url)
                index = len(report.pages)
                for vp in viewports:
                    say(f"Checking {page_url} on {vp}")
                    found = _check_view(browser, page_url, vp, index, shots_dir, report, raw,
                                        check_links=links and vp == viewports[-1], max_links=max_links, say=say)
                    if vp == viewports[-1] and pages > 1:
                        for link in found:
                            clean = urldefrag(link)[0]
                            if (_same_site(clean, url) and clean not in seen
                                    and not re.search(r"\.(pdf|zip|jpe?g|png|gif|webp|svg|mp4|docx?|xlsx?)$", clean, re.I)):
                                seen.add(clean)
                                queue.append(clean)
        finally:
            browser.close()

    report.issues = _merge(raw)
    errors = sum(1 for i in report.issues if i.severity == "error")
    warnings = len(report.issues) - errors
    report.score = max(0, 100 - errors * SEVERITY_WEIGHT["error"] - warnings * SEVERITY_WEIGHT["warning"])
    report.seconds = time.time() - report.started
    return report


def _check_view(browser, page_url, vp, index, shots_dir, report, raw, check_links, max_links, say) -> list:
    size = VIEWPORTS[vp]
    context = browser.new_context(viewport={"width": size["width"], "height": size["height"]},
                                  is_mobile=size["mobile"], has_touch=size["mobile"],
                                  user_agent=PHONE_UA if vp == "phone" else None, device_scale_factor=1)
    page = context.new_page()
    console, failed = [], []
    page.on("console", lambda m: m.type == "error" and console.append(m.text))
    page.on("pageerror", lambda e: console.append(str(e)))
    page.on("response", lambda r: r.status >= 400 and failed.append((r.url, r.status)))
    page.on("requestfailed", lambda r: failed.append((r.url, r.failure or "failed")))
    try:
        page.goto(page_url, wait_until="load", timeout=45000)
    except Exception as error:  # noqa: BLE001
        raw.append(dict(page=page_url, viewport=vp, rule="failed-request", severity="error",
                        message=f"The page did not open: {str(error).splitlines()[0][:200]}", selector=None,
                        snippet=None, text="", rect=None, details={}))
        context.close()
        return []
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001 - pages with live connections never go idle
        pass
    # Scroll through once so lazy images and scroll animations settle, then back to the top.
    page.evaluate("""async () => {
        const step = innerHeight * 0.8;
        for (let y = 0, i = 0; y < document.documentElement.scrollHeight && i < 40; y += step, i++) {
            scrollTo(0, y); await new Promise(r => setTimeout(r, 90));
        }
        scrollTo(0, 0); await new Promise(r => setTimeout(r, 250));
    }""")
    result = page.evaluate(CHECKS_JS, {})
    for item in result["issues"]:
        raw.append(dict(item, page=page_url, viewport=vp))
    broken_images = {i["details"].get("src") for i in result["issues"] if i["rule"] == "broken-image"}
    for text in dict.fromkeys(console):
        if text.startswith("Failed to load resource"):
            continue  # the failed request itself is reported below, with its address
        raw.append(dict(page=page_url, viewport=vp, rule="console-error", severity="warning",
                        message=f"JavaScript error: {text[:200]}", selector=None, snippet=None, text="", rect=None,
                        details={"error": text[:500]}))
    for res_url, status in dict.fromkeys(failed):
        if res_url.startswith("data:") or res_url in broken_images:
            continue
        raw.append(dict(page=page_url, viewport=vp, rule="failed-request", severity="error",
                        message=f"{status}: {res_url[:160]}", selector=None, snippet=None, text="", rect=None,
                        details={"url": res_url, "status": status}))

    if check_links:
        _check_links(page, context, page_url, result["links"], max_links, raw, vp, say)

    height = min(result["meta"]["pageHeight"], MAX_SHOT_HEIGHT)
    path = os.path.join(shots_dir, f"p{index}-{vp}.png")
    page.screenshot(path=path, full_page=height == result["meta"]["pageHeight"],
                    clip=None if height == result["meta"]["pageHeight"] else
                    {"x": 0, "y": 0, "width": size["width"], "height": height})
    report.screenshots.append(PageShot(page_url, vp, path, size["width"], height))
    context.close()
    return result["links"]


def _check_links(page, context, page_url, links, max_links, raw, vp, say) -> None:
    base = urldefrag(page_url)[0]
    # In-page anchors: the section has to exist.
    anchors = page.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')]
        .map(a => a.getAttribute('href').slice(1)).filter(h => h && h !== 'top')
        .filter(h => !document.getElementById(decodeURIComponent(h)) && !document.getElementsByName(decodeURIComponent(h)).length)""")
    for name in dict.fromkeys(anchors):
        _link_issue(page, raw, page_url, vp, f'a[href="#{name}"]', "broken-anchor",
                    f'Links to "#{name}", but no element on the page has that id.', {"href": "#" + name})
    targets = [h for h in links if not urldefrag(h)[0] == base][:max_links]
    for n, href in enumerate(targets, 1):
        say(f"Checking links {n}/{len(targets)}")
        status = None
        for method in ("head", "get"):
            try:
                response = getattr(context.request, method)(href, timeout=12000, max_redirects=8)
                status = response.status
                if status not in (403, 405, 501) or method == "get":
                    break
            except Exception as error:  # noqa: BLE001
                status = str(error).splitlines()[0][:80]
        if isinstance(status, int) and (status < 400 or status in (401, 403, 429, 999)):
            continue  # 401/403/429/999 usually mean "real page, but bots are blocked"
        attr = href.replace('"', '\\"')
        _link_issue(page, raw, page_url, vp, None, "broken-link", f"Link is broken ({status}): {href[:160]}",
                    {"href": href, "status": status}, href=attr)


def _link_issue(page, raw, page_url, vp, selector, rule, message, details, href=None) -> None:
    found = page.evaluate("""([sel, href]) => {
        const el = sel ? document.querySelector(sel) : [...document.querySelectorAll('a[href]')].find(a => a.href === href);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { rect: { x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height) },
                 snippet: el.outerHTML.slice(0, 200), text: el.innerText.trim().slice(0, 80) };
    }""", [selector, href])
    raw.append(dict(page=page_url, viewport=vp, rule=rule, severity="error", message=message,
                    selector=selector or (f'a[href="{href}"]' if href else None),
                    snippet=found and found["snippet"], text=(found and found["text"]) or "",
                    rect=found and found["rect"], details=details))


def _generic(selector: str | None) -> str:
    """The selector without positions, so the same component in many places reads as one."""
    return re.sub(r":nth-of-type\(\d+\)", "", selector or "")


def _group(item: dict) -> str:
    """Issues with the same cause share a group: fixing one CSS rule fixes all of them."""
    rule, d = item["rule"], item.get("details") or {}
    if rule == "low-contrast":
        return f"{d.get('color')} on {d.get('background')}"
    if rule == "small-text":
        return f"{d.get('fontSize')}px"
    if rule in ("small-tap-target", "missing-name", "missing-alt", "clipped-text", "overflowing-element",
                "heavy-image", "oversized-image"):
        last = _generic(item.get("selector")).split(" > ")[-1]
        last = re.sub(r"#[\w-]*\d[\w-]*", "", last)  # ids with numbers are per-item (#post_123)
        tag = re.match(r"[a-z0-9]*", (item.get("snippet") or "<x").lstrip("<")).group(0)
        return last or tag or item.get("selector") or ""
    return item.get("selector") or re.sub(r"[0-9.]+", "#", item["message"])


def _merge(raw: list[dict]) -> list[Issue]:
    """One issue per cause, listing every place and every screen size where it shows."""
    merged: dict[str, Issue] = {}
    order = {"error": 0, "warning": 1}
    for item in raw:
        group = _group(item)
        key = f"{item['page']}|{item['rule']}|{group}"
        issue = merged.get(key)
        if issue is None:
            issue = merged[key] = Issue(0, item["page"], item["rule"], item["severity"], item["message"],
                                        item.get("selector"), item.get("snippet"), item.get("text", ""), [], {},
                                        item.get("details") or {}, group=group)
        if item["viewport"] not in issue.viewports:
            issue.viewports.append(item["viewport"])
        place = next((pl for pl in issue.places if pl["selector"] == item.get("selector")), None)
        if place is None:
            place = {"selector": item.get("selector"), "snippet": item.get("snippet"), "text": item.get("text", ""),
                     "rects": {}}
            issue.places.append(place)
        if item.get("rect"):
            place["rects"][item["viewport"]] = item["rect"]
            if place is issue.places[0]:
                issue.rects[item["viewport"]] = item["rect"]
    for issue in merged.values():
        issue.count = len(issue.places)
        if issue.count > 1:
            issue.message += f" Found in {issue.count} places."
        issue.places = issue.places[:20]
    issues = sorted(merged.values(), key=lambda i: (order.get(i.severity, 2), list(RULES).index(i.rule)
                                                    if i.rule in RULES else 99, -i.count, i.page))
    for n, issue in enumerate(issues, 1):
        issue.id = n
    return issues


def compare(before: dict, after: Report) -> dict:
    """What changed since an earlier report: fixed, still there, and new."""
    old = {i["key"]: i for i in before.get("issues", [])}
    new = {i.key: i for i in after.issues}
    return {
        "fixed": [{"rule": o["rule"], "message": o["message"], "selector": o["selector"]}
                  for k, o in old.items() if k not in new],
        "remaining": [i.id for k, i in new.items() if k in old],
        "new": [i.id for k, i in new.items() if k not in old],
        "score_before": before.get("summary", {}).get("score"), "score_after": after.score,
    }


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
