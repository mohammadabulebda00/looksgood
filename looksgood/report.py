"""Mark the issues on the screenshots, cut a close-up of each one, and write report.html and report.json."""

from __future__ import annotations

import html
import json
import os
from collections import defaultdict

from PIL import Image, ImageDraw, ImageFont

from . import __version__
from .engine import RULES, Report

COLORS = {"error": (220, 38, 38), "warning": (217, 119, 6)}
PAD = 70


def _font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _mark(draw: ImageDraw.ImageDraw, rect: dict, number: int, color, offset=(0, 0), width=3) -> None:
    x, y = rect["x"] - offset[0], rect["y"] - offset[1]
    w, h = max(rect["w"], 4), max(rect["h"], 4)
    draw.rectangle((x - 3, y - 3, x + w + 3, y + h + 3), outline=color, width=width)
    label = str(number)
    font = _font(15)
    tw = draw.textlength(label, font=font)
    bx, by = max(0, x - 3), max(0, y - 25)
    draw.rounded_rectangle((bx, by, bx + tw + 14, by + 22), 6, fill=color)
    draw.text((bx + 7, by + 2), label, font=font, fill="white")


def annotate(report: Report) -> None:
    by_shot = defaultdict(list)
    extra = defaultdict(list)
    for issue in report.issues:
        for vp, rect in issue.rects.items():
            by_shot[(issue.page, vp)].append((issue, rect))
        for place in issue.places[1:]:
            for vp, rect in place["rects"].items():
                extra[(issue.page, vp)].append((issue, rect))
    for shot in report.screenshots:
        marks = by_shot.get((shot.page, shot.viewport), [])
        if not marks:
            continue
        clean = Image.open(shot.path).convert("RGB")
        marked = clean.copy()
        draw = ImageDraw.Draw(marked)
        for issue, rect in marks + extra.get((shot.page, shot.viewport), []):
            if rect["y"] > shot.height:
                continue
            _mark(draw, rect, issue.id, COLORS[issue.severity])
        base = os.path.splitext(shot.path)[0]
        for issue, rect in marks:
            if rect["y"] > shot.height:
                continue
            left = max(0, rect["x"] - PAD)
            top = max(0, rect["y"] - PAD)
            right = min(clean.width, rect["x"] + max(rect["w"], 1) + PAD)
            bottom = min(clean.height, rect["y"] + max(rect["h"], 1) + PAD)
            if right - left < 260:
                grow = (260 - (right - left)) // 2
                left, right = max(0, left - grow), min(clean.width, right + grow)
            if bottom - top > 700:
                bottom = top + 700
            crop = clean.crop((left, top, right, bottom))
            _mark(ImageDraw.Draw(crop), rect, issue.id, COLORS[issue.severity], offset=(left, top))
            path = f"{base}-issue{issue.id}.png"
            crop.save(path)
            issue.shots[shot.viewport] = path
        marked.save(base + "-marked.png")
        shot.path = base + "-marked.png"


def write(report: Report, before: dict | None = None) -> dict:
    annotate(report)
    data = report.to_json()
    if before is not None:
        from .engine import compare

        data["compare"] = compare(before, report)
    with open(os.path.join(report.out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    with open(os.path.join(report.out_dir, "report.html"), "w", encoding="utf-8") as f:
        f.write(render(report, data.get("compare")))
    return data


def _rel(report: Report, path: str) -> str:
    return os.path.relpath(path, report.out_dir).replace("\\", "/")


def render(report: Report, change: dict | None = None) -> str:
    e = html.escape
    s = report.summary()
    tone = "good" if s["score"] >= 90 else "ok" if s["score"] >= 60 else "bad"
    cards = []
    for i in report.issues:
        chips = "".join(f'<span class="chip">{e(v)}</span>' for v in i.viewports)
        shots = "".join(f'<figure><img loading="lazy" src="{e(_rel(report, p))}" alt="Close-up of issue {i.id} on {e(v)}">'
                        f"<figcaption>{e(v)}</figcaption></figure>" for v, p in i.shots.items())
        code = ""
        if i.selector:
            code += f'<p class="label">Where</p><code class="sel">{e(i.selector)}</code>'
        if i.snippet:
            code += f'<pre>{e(i.snippet)}</pre>'
        if i.count > 1:
            more = "".join(f"<li><code>{e(pl['selector'] or '')}</code></li>" for pl in i.places[1:12])
            code += f'<details><summary>{i.count - 1} more place{"s" if i.count > 2 else ""}</summary><ul class="more">{more}</ul></details>'
        page = f'<p class="page">{e(i.page)}</p>' if len(report.pages) > 1 else ""
        cards.append(f"""
<article class="issue {i.severity}" data-sev="{i.severity}" data-vp="{' '.join(i.viewports)}" id="issue-{i.id}">
  <header><span class="num">{i.id}</span><h3>{e(RULES.get(i.rule, i.rule))}</h3><span class="sev">{i.severity}</span></header>
  <p class="msg">{e(i.message)}</p>{page}
  <div class="chips">{chips}</div>
  {f'<div class="shots">{shots}</div>' if shots else ''}
  {code}
</article>""")
    pages = "".join(f'<figure class="full"><img loading="lazy" src="{e(_rel(report, sh.path))}" alt="{e(sh.viewport)} screenshot">'
                    f"<figcaption>{e(sh.viewport)} · {sh.width}px{' · ' + e(sh.page) if len(report.pages) > 1 else ''}</figcaption></figure>"
                    for sh in report.screenshots)
    delta = ""
    if change:
        delta = (f'<p class="delta"><b>{len(change["fixed"])}</b> fixed · <b>{len(change["remaining"])}</b> still there · '
                 f'<b>{len(change["new"])}</b> new · score {change["score_before"]} → {change["score_after"]}</p>')
    empty = '<p class="empty">No problems found on these screen sizes. It really does look good.</p>' if not report.issues else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>looksgood · {e(s['url'])}</title>
<style>
:root {{ --ink:#17181c; --muted:#5d6270; --line:#e4e4e0; --bg:#f7f7f4; --card:#fff; --err:#dc2626; --warn:#d97706; --ok:#15803d; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--bg); }}
main {{ max-width:1120px; margin:0 auto; padding:32px 20px 80px; }}
.top {{ display:flex; gap:24px; align-items:center; flex-wrap:wrap; margin-bottom:24px; }}
.score {{ width:112px; height:112px; border-radius:50%; display:grid; place-items:center; font:700 38px/1 system-ui;
  border:8px solid; flex:none; }}
.score.good {{ border-color:var(--ok); color:var(--ok); }} .score.ok {{ border-color:var(--warn); color:var(--warn); }}
.score.bad {{ border-color:var(--err); color:var(--err); }}
h1 {{ font-size:24px; margin:0 0 4px; word-break:break-all; }}
.meta {{ color:var(--muted); margin:0; }}
.counts {{ display:flex; gap:16px; margin-top:8px; font-weight:600; }}
.counts .e {{ color:var(--err); }} .counts .w {{ color:var(--warn); }}
.delta {{ background:#eef6ee; border:1px solid #cfe5cf; padding:10px 14px; border-radius:10px; }}
.bar {{ display:flex; gap:8px; flex-wrap:wrap; margin:20px 0; position:sticky; top:0; background:var(--bg); padding:10px 0; z-index:2; }}
.bar button {{ font:inherit; border:1px solid var(--line); background:var(--card); padding:8px 14px; border-radius:999px; cursor:pointer; min-height:40px; }}
.bar button[aria-pressed=true] {{ background:var(--ink); color:#fff; border-color:var(--ink); }}
.issue {{ background:var(--card); border:1px solid var(--line); border-left:5px solid var(--warn); border-radius:12px; padding:18px 20px; margin:0 0 14px; }}
.issue.error {{ border-left-color:var(--err); }}
.issue header {{ display:flex; align-items:center; gap:10px; }}
.issue h3 {{ margin:0; font-size:17px; flex:1; }}
.num {{ background:var(--ink); color:#fff; border-radius:7px; padding:1px 9px; font-weight:700; font-size:14px; }}
.sev {{ font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); }}
.msg {{ margin:8px 0; }}
.page {{ color:var(--muted); font-size:13px; margin:0 0 6px; word-break:break-all; }}
.chips {{ display:flex; gap:6px; }}
.chip {{ font-size:12px; background:#f0f0ec; border-radius:999px; padding:2px 10px; color:var(--muted); }}
.shots {{ display:flex; gap:12px; overflow-x:auto; margin:14px 0 6px; }}
figure {{ margin:0; }}
.shots img {{ max-height:260px; max-width:100%; border:1px solid var(--line); border-radius:8px; display:block; }}
figcaption {{ font-size:12px; color:var(--muted); margin-top:4px; }}
.label {{ font-size:12px; color:var(--muted); margin:12px 0 2px; text-transform:uppercase; letter-spacing:.06em; }}
code.sel {{ font:13px ui-monospace,Consolas,monospace; background:#f3f3ef; padding:3px 8px; border-radius:6px; word-break:break-all; display:inline-block; }}
pre {{ font:12.5px/1.5 ui-monospace,Consolas,monospace; background:#1b1d22; color:#e6e6e6; padding:10px 12px; border-radius:8px; overflow-x:auto; white-space:pre-wrap; word-break:break-all; }}
h2 {{ margin:40px 0 12px; font-size:20px; }}
.fulls {{ display:flex; gap:16px; align-items:flex-start; overflow-x:auto; }}
.full img {{ width:320px; border:1px solid var(--line); border-radius:8px; }}
details {{ margin-top:8px; }} summary {{ cursor:pointer; color:var(--muted); min-height:32px; }}
.more {{ margin:6px 0 0; padding-left:18px; font-size:13px; }}
.empty {{ font-size:18px; color:var(--ok); font-weight:600; }}
.foot {{ color:var(--muted); font-size:13px; margin-top:40px; }}
</style></head>
<body><main>
<section class="top">
  <div class="score {tone}" aria-label="Score {s['score']} out of 100">{s['score']}</div>
  <div>
    <h1>{e(s['url'])}</h1>
    <p class="meta">{len(report.pages)} page{'s' if len(report.pages) != 1 else ''} · {', '.join(report.viewports)} · {s['seconds']}s</p>
    <p class="counts"><span class="e">{s['errors']} errors</span><span class="w">{s['warnings']} warnings</span></p>
  </div>
</section>
{delta}
<nav class="bar" aria-label="Filter">
  <button data-f="all" aria-pressed="true">All</button><button data-f="error" aria-pressed="false">Errors</button>
  <button data-f="warning" aria-pressed="false">Warnings</button>
  {''.join(f'<button data-f="{v}" aria-pressed="false">{v.title()}</button>' for v in report.viewports)}
</nav>
{empty}{''.join(cards)}
<h2>Full pages</h2>
<div class="fulls">{pages}</div>
<p class="foot">Made by looksgood {__version__}. Numbers on the screenshots match the issue numbers.</p>
</main>
<script>
document.querySelectorAll('.bar button').forEach(b => b.addEventListener('click', () => {{
  document.querySelectorAll('.bar button').forEach(x => x.setAttribute('aria-pressed', x === b));
  const f = b.dataset.f;
  document.querySelectorAll('.issue').forEach(i => i.hidden = !(f === 'all' || i.dataset.sev === f || i.dataset.vp.split(' ').includes(f)));
}}));
</script>
</body></html>"""

def export(report, pdf, history):
    """Keep optional run history separate from the replaceable report files."""
    from pathlib import Path
    import hashlib
    import shutil
    import time
    from PIL import ImageChops, ImageOps

    root = Path(report.out_dir)
    if history:
        archive = root / "history" / hashlib.sha256(report.url.encode()).hexdigest()[:16]
        archive.mkdir(parents=True, exist_ok=True)
        previous = sorted(archive.glob("*/index.json"))
        old = json.loads(previous[-1].read_text("utf-8")) if previous else {}
        run = archive / str(time.time_ns())
        run.mkdir()
        index = {}
        for n, shot in enumerate(report.screenshots):
            key = json.dumps([shot.page, shot.viewport])
            name = f"{n}.png"
            original = Path(shot.path.removesuffix("-marked.png") + ".png") if shot.path.endswith("-marked.png") else Path(shot.path)
            shutil.copyfile(original, run / name)
            index[key] = name
            if key in old and old[key].split(".")[0].isdigit() and old[key].endswith(".png"):
                prior = previous[-1].parent / old[key]
                if prior.is_file() and prior.resolve().parent == previous[-1].parent.resolve():
                    with Image.open(prior) as a, Image.open(original) as b:
                        size = max(a.width, b.width), max(a.height, b.height)
                        def padded(image):
                            canvas = Image.new("RGB", size)
                            canvas.paste(image, (0, 0))
                            return canvas
                        diff = ImageChops.difference(padded(a), padded(b))
                        ImageOps.autocontrast(diff).save(run / f"{n}-diff.png")
        (run / "index.json").write_text(json.dumps(index), encoding="utf-8")
        with (archive / "scores.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(report.summary(), run=run.name)) + "\n")
    if pdf:
        from .engine import launch
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page()
            page.goto((root / "report.html").as_uri())
            page.evaluate("async () => Promise.all([...document.images].map(i => {i.loading='eager';return i.decode()}))")
            page.pdf(path=str(root / "report.pdf"), format="A4", print_background=True)
            browser.close()
