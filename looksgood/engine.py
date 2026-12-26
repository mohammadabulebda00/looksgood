"""Open pages in a real browser at several screen sizes, run the checks, and collect the evidence."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path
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
    url = url.strip().strip('"')
    if not url:
        raise ValueError("Give a web address, localhost:PORT or an .html file.")
    if os.path.exists(url):
        return Path(url).resolve().as_uri()  # also encodes spaces and # in file names
    if not re.match(r"^[a-z]+://", url, re.I):
        if re.match(r"^(\.{0,2}[\\/]|[a-z]:)", url, re.I) or re.search(r"^[^/]*\.html?$", url, re.I):
            raise ValueError(f"No such file: {url}")
        url = ("http://" if re.match(r"^(localhost|127\.|\[::1\])", url) else "https://") + url
    return url


def _origin(url):
    try:
        p = urlparse(url)
        if p.scheme in ("https", "http") and p.hostname and p.username is None and "\\" not in p.netloc:
            return p.scheme, p.hostname, p.port if p.port is not None else (443 if p.scheme == "https" else 80)
    except ValueError:
        pass
    return None


def _route(route, origin, headers):
    if not origin or _origin(route.request.url) != origin:
        return route.continue_()
    # continue_(headers=...) also applies overrides to redirects. Fetch exactly one hop.
    from playwright.sync_api import Error
    try:
        response = route.fetch(headers={**route.request.headers, **headers}, max_redirects=0)
    except Error:
        return route.abort("failed")
    try:
        route.fulfill(response=response)
    finally:
        response.dispose()


def _same_site(a: str, b: str) -> bool:
    pa, pb = urlparse(a), urlparse(b)
    return pa.scheme == pb.scheme and pa.netloc == pb.netloc


class _Screen(threading.Thread):
    """One browser for one screen size. Playwright objects stay on the thread that made them."""

    def __init__(self, viewport: str):
        super().__init__(daemon=True, name=f"looksgood-{viewport}")
        self.jobs: queue.Queue = queue.Queue()
        self.start()

    def submit(self, *args) -> Future:
        future: Future = Future()
        self.jobs.put((future, args))
        return future

    def close(self) -> None:
        self.jobs.put(None)
        self.join(30)

    def run(self) -> None:
        playwright = browser = None
        try:
            from playwright.sync_api import sync_playwright

            playwright = sync_playwright().start()
            browser = launch(playwright)
        except Exception as error:  # noqa: BLE001 - reported through every job
            failure = error
        while True:
            job = self.jobs.get()
            if job is None:
                break
            future, args = job
            try:
                if browser is None:
                    raise failure
                future.set_result(_check_view(browser, *args))
            except Exception as error:  # noqa: BLE001
                future.set_exception(error)
        if browser is not None:
            browser.close()
        if playwright is not None:
            playwright.stop()


def check(url: str, out_dir: str = "looksgood-report", viewports: list | None = None, pages: int = 1,
          links: bool = True, max_links: int = 60, progress: Callable[[str], None] | None = None,
          dark: bool = False, wait_for: str | None = None, delay: float = 0, ignore: list | None = None,
          headers: dict | None = None, storage_state: str | None = None) -> Report:
    """Check a page (and, with pages > 1, the pages it links to) on every screen size at once.

    dark: emulate the dark colour scheme. wait_for: a CSS selector to wait for before measuring.
    delay: extra seconds after load. ignore: rules to skip, "rule" or "rule:part-of-selector".
    headers: extra HTTP headers. storage_state: a Playwright storage file, for pages behind a login.
    """
    say = progress or (lambda message: None)
    url = normalize_url(url)
    viewports = [v for v in (viewports or list(VIEWPORTS)) if v in VIEWPORTS] or list(VIEWPORTS)
    shots_dir = os.path.join(out_dir, "shots")
    os.makedirs(shots_dir, exist_ok=True)
    for name in os.listdir(shots_dir):
        if re.fullmatch(r"p\d+-(phone|tablet|desktop)(-marked|-issue\d+)?\.png", name):
            os.remove(os.path.join(shots_dir, name))
    report = Report(url=url, started=time.time(), viewports=viewports, out_dir=os.path.abspath(out_dir))
    raw: list[dict] = []

    options = {"origin": _origin(url), "dark": dark, "wait_for": wait_for, "delay": delay, "headers": headers,
               "storage_state": storage_state}
    link_cache: dict = {}
    screens = [_Screen(vp) for vp in viewports]
    try:
        waiting, seen = [url], {urldefrag(url)[0]}
        while waiting and len(report.pages) < max(1, pages):
            page_url = waiting.pop(0)
            report.pages.append(page_url)
            index = len(report.pages)
            say(f"Checking {page_url} on {', '.join(viewports)}")
            jobs = [screen.submit(page_url, vp, index, shots_dir, options) for vp, screen in zip(viewports, screens)]
            results = [job.result() for job in jobs]  # in screen order, so two runs number issues alike
            for found in results:
                raw += found["raw"]
                if found["shot"]:
                    report.screenshots.append(found["shot"])
            targets = list(dict.fromkeys(h for result in results for h in result["links"]))
            if links:
                candidates = [h for h in targets if urldefrag(h)[0] != urldefrag(page_url)[0]]
                selected = set(candidates[:max_links])
                for found, vp in zip(results, viewports):
                    subset = dict(found, links=[h for h in found["links"] if h in selected])
                    _check_links(subset, page_url, vp, max_links, raw, say, link_cache, headers, options["origin"])
            if pages > 1:
                for link in targets:
                    clean = urldefrag(link)[0]
                    if (_same_site(clean, url) and clean not in seen
                            and not re.search(r"\.(pdf|zip|jpe?g|png|gif|webp|svg|mp4|docx?|xlsx?)$", clean, re.I)):
                        seen.add(clean)
                        waiting.append(clean)
    finally:
        for screen in screens:
            screen.close()

    report.issues = _merge([item for item in raw if not _ignored(item, ignore or [])])
    errors = sum(1 for i in report.issues if i.severity == "error")
    warnings = len(report.issues) - errors
    report.score = max(0, 100 - errors * SEVERITY_WEIGHT["error"] - warnings * SEVERITY_WEIGHT["warning"])
    report.seconds = time.time() - report.started
    return report


def _ignored(item: dict, ignore: list) -> bool:
    for entry in ignore:
        rule, _, part = entry.partition(":")
        if item["rule"] == rule.strip() and (not part or part.strip() in (item.get("selector") or "")):
            return True
    return False


def _check_view(browser, page_url, vp, index, shots_dir, options) -> dict:
    size = VIEWPORTS[vp]
    raw: list[dict] = []
    out = {"raw": raw, "links": [], "shot": None, "anchors": [], "elements": {}}
    context = browser.new_context(viewport={"width": size["width"], "height": size["height"]},
                                  is_mobile=size["mobile"], has_touch=size["mobile"],
                                  user_agent=PHONE_UA if vp == "phone" else None, device_scale_factor=1,
                                  color_scheme="dark" if options["dark"] else "light",
                                  service_workers="block" if options["headers"] else "allow",
                                  storage_state=options["storage_state"])
    if options["headers"]:
        context.route("**/*", lambda route: _route(route, options["origin"], options["headers"]))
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
        return out
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001 - pages with live connections never go idle
        pass
    if options["wait_for"]:
        try:
            page.wait_for_selector(options["wait_for"], timeout=15000)
        except Exception:  # noqa: BLE001
            raw.append(dict(page=page_url, viewport=vp, rule="failed-request", severity="error",
                            message=f"Waited 15s but nothing matched {options['wait_for']!r}.", selector=None,
                            snippet=None, text="", rect=None, details={}))
    if options["delay"]:
        page.wait_for_timeout(min(float(options["delay"]), 60) * 1000)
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

    out["links"] = result["links"]
    out["anchors"] = page.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')]
        .map(a => a.getAttribute('href').slice(1)).filter(h => h && h !== 'top')
        .filter(h => {
            try { h = decodeURIComponent(h); } catch { return true; }
            return !document.getElementById(h) && !document.getElementsByName(h).length;
        })""")
    # Where each link sits, so a broken one can be boxed on the screenshot after the page is closed.
    out["elements"] = page.evaluate("""() => { const map = {};
        for (const el of document.querySelectorAll('a[href]')) {
            const r = el.getBoundingClientRect();
            const info = { rect: { x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height) },
                           snippet: el.outerHTML.slice(0, 200), text: (el.innerText || el.textContent || "").trim().slice(0, 80) };
            map[el.href] ??= info; map[el.getAttribute('href')] ??= info;
        }
        return map; }""")

    height = min(result["meta"]["pageHeight"], MAX_SHOT_HEIGHT)
    path = os.path.join(shots_dir, f"p{index}-{vp}.png")
    page.screenshot(path=path, full_page=True,  # a clip alone would stop at the bottom of the window
                    clip=None if height == result["meta"]["pageHeight"] else
                    {"x": 0, "y": 0, "width": size["width"], "height": height})
    out["shot"] = PageShot(page_url, vp, path, size["width"], height)
    context.close()
    return out


def _link_status(href: str, headers: dict | None):
    """The HTTP status of a link, or a short error text. HEAD first, GET when the server dislikes HEAD."""
    status = None
    for method in ("HEAD", "GET"):
        try:
            request = urllib.request.Request(href, method=method, headers={"User-Agent": PHONE_UA, "Accept": "*/*"})
            for name, value in (headers or {}).items():
                request.add_unredirected_header(name, value)
            with urllib.request.urlopen(request, timeout=12) as response:
                return response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except Exception as error:  # noqa: BLE001 - DNS, TLS, refused, bad address
            status = str(getattr(error, "reason", error)).splitlines()[0][:80]
    return status


def _check_links(found, page_url, vp, max_links, raw, say, cache, headers, origin) -> None:
    def issue(selector, rule, message, details, info):
        raw.append(dict(page=page_url, viewport=vp, rule=rule, severity="error", message=message, selector=selector,
                        snippet=info and info["snippet"], text=(info and info["text"]) or "",
                        rect=info and info["rect"], details=details))

    # In-page anchors: the section has to exist.
    for name in dict.fromkeys(found["anchors"]):
        issue(f'a[href="#{name}"]', "broken-anchor", f'Links to "#{name}", but no element on the page has that id.',
              {"href": "#" + name}, found["elements"].get("#" + name))
    base = urldefrag(page_url)[0]
    targets = [h for h in found["links"] if urldefrag(h)[0] != base][:max_links]
    todo = [h for h in targets if h not in cache]
    if todo:
        with ThreadPoolExecutor(max_workers=10) as pool:
            jobs = {pool.submit(_link_status, h, headers if origin and _origin(h) == origin else None): h for h in todo}
            for n, job in enumerate(as_completed(jobs), 1):
                cache[jobs[job]] = job.result()
                say(f"Checking links {n}/{len(todo)}")
    for href in targets:
        status = cache[href]
        if isinstance(status, int) and (status < 400 or status in (401, 403, 429, 999)):
            continue  # 401/403/429/999 usually mean "real page, but bots are blocked"
        attr = href.replace('"', '\\"')
        issue(f'a[href="{attr}"]', "broken-link", f"Link is broken ({status}): {href[:160]}",
              {"href": href, "status": status}, found["elements"].get(href))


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
