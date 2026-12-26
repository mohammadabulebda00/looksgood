"""The app for people who don't use a terminal: a small page in your browser, served from this computer.

    looksgood ui      (or just double-click looksgood.exe)
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__

OUT = os.path.join(tempfile.gettempdir(), "looksgood-app")
TOKEN = secrets.token_urlsafe(16)
STATE = {"running": False, "log": "", "result": None, "error": None, "last": None, "seen": time.time()}

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>looksgood</title>
<style>
:root { --ink:#17181c; --muted:#5d6270; --line:#e2e2dd; --bg:#f7f7f4; --accent:#1f5f3f; --err:#dc2626; }
* { box-sizing:border-box; }
body { margin:0; font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--bg); }
main { max-width:760px; margin:0 auto; padding:56px 20px; }
.brand { font-weight:800; font-size:15px; letter-spacing:.02em; color:var(--accent); margin:0 0 18px; }
h1 { font-size:clamp(30px,5vw,44px); line-height:1.1; margin:0 0 12px; letter-spacing:-.01em; }
.lead { color:var(--muted); margin:0 0 32px; font-size:18px; }
form { background:#fff; border:1px solid var(--line); border-radius:16px; padding:22px; }
label.field { display:block; font-weight:600; margin-bottom:8px; }
.row { display:flex; gap:10px; flex-wrap:wrap; }
input[type=text] { flex:1 1 320px; font:inherit; padding:14px 16px; border:1.5px solid #cfcfca; border-radius:10px; min-height:52px; }
input[type=text]:focus { outline:3px solid #bfe0cc; border-color:var(--accent); }
button { font:inherit; font-weight:700; border:0; border-radius:10px; padding:0 26px; min-height:52px; background:var(--accent); color:#fff; cursor:pointer; }
button:disabled { opacity:.55; cursor:progress; }
button.ghost { background:#fff; color:var(--ink); border:1.5px solid #cfcfca; font-weight:600; }
.hint { color:var(--muted); font-size:14px; margin:10px 0 0; }
fieldset { border:0; padding:0; margin:18px 0 0; display:flex; gap:18px; flex-wrap:wrap; align-items:center; }
legend { font-weight:600; margin-bottom:8px; padding:0; }
fieldset label { display:flex; gap:8px; align-items:center; min-height:32px; }
input[type=checkbox] { width:20px; height:20px; accent-color:var(--accent); }
input[type=number] { width:76px; font:inherit; padding:8px; border:1.5px solid #cfcfca; border-radius:8px; }
#status { margin:22px 0 0; min-height:24px; color:var(--muted); }
#status.err { color:var(--err); }
.result { display:none; margin-top:26px; background:#fff; border:1px solid var(--line); border-radius:16px; padding:22px; }
.result.on { display:block; }
.score { font-size:54px; font-weight:800; line-height:1; }
.counts { color:var(--muted); margin:6px 0 18px; }
.actions { display:flex; gap:10px; flex-wrap:wrap; }
.actions a { display:inline-flex; align-items:center; min-height:52px; padding:0 22px; border-radius:10px; background:var(--ink); color:#fff; font-weight:700; text-decoration:none; }
.change { background:#eef6ee; border-radius:10px; padding:10px 14px; margin-bottom:16px; }
footer { margin-top:48px; color:var(--muted); font-size:14px; }
</style></head>
<body><main>
<p class="brand">looksgood</p>
<h1>Does your website really look good on every screen?</h1>
<p class="lead">Paste an address. looksgood opens it on a phone, a tablet and a desktop, and shows you every place where text overflows, overlaps, is too faint, too small to tap, or where a link or image is broken.</p>
<form id="f">
  <label class="field" for="url">Website address</label>
  <div class="row">
    <input type="text" id="url" name="url" placeholder="https://your-site.com or localhost:3000" autocomplete="url" required>
    <button id="go" type="submit">Check it</button>
  </div>
  <p class="hint">Works with live sites, your local dev server, and .html files on this computer.</p>
  <fieldset><legend>Screens</legend>
    <label><input type="checkbox" name="vp" value="phone" checked> Phone</label>
    <label><input type="checkbox" name="vp" value="tablet" checked> Tablet</label>
    <label><input type="checkbox" name="vp" value="desktop" checked> Desktop</label>
    <label>Pages <input type="number" id="pages" min="1" max="30" value="1"></label>
    <label><input type="checkbox" id="dark"> Dark mode</label>
  </fieldset>
</form>
<p id="status" role="status" aria-live="polite"></p>
<section class="result" id="result" aria-live="polite">
  <div class="change" id="change" hidden></div>
  <div class="score" id="score"></div>
  <p class="counts" id="counts"></p>
  <div class="actions"><a id="open" href="#" target="_blank" rel="noopener">See the full report</a>
    <button class="ghost" id="again" type="button">Check again after changes</button></div>
</section>
<footer>Everything runs on this computer. Version __VERSION__.</footer>
</main>
<script>
const T = "__TOKEN__";
const $ = id => document.getElementById(id);
const api = (path, body) => fetch(path + (path.includes('?') ? '&' : '?') + 't=' + T,
  body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {}).then(r => r.json());
let polling;
function start(again) {
  const vps = [...document.querySelectorAll('input[name=vp]:checked')].map(x => x.value);
  if (!vps.length) { $('status').textContent = 'Pick at least one screen.'; return; }
  $('go').disabled = $('again').disabled = true; $('status').className = '';
  $('status').textContent = 'Opening the page…';
  api('/api/check', {url: $('url').value, viewports: vps, pages: +$('pages').value || 1, dark: $('dark').checked, again})
    .then(() => { clearInterval(polling); polling = setInterval(poll, 700); });
}
function poll() {
  api('/api/status').then(s => {
    if (s.running) { $('status').textContent = s.log || 'Checking…'; return; }
    clearInterval(polling); $('go').disabled = $('again').disabled = false;
    if (s.error) { $('status').className = 'err'; $('status').textContent = s.error; return; }
    const r = s.result; $('status').textContent = '';
    $('score').textContent = r.score + ' / 100';
    $('counts').textContent = `${r.errors} errors · ${r.warnings} warnings · ${r.pages.length} page(s)`;
    $('open').href = '/report/report.html?t=' + T;
    const c = s.change;
    $('change').hidden = !c;
    if (c) $('change').textContent = `Since last check: ${c.fixed.length} fixed, ${c.remaining.length} still there, ${c.new.length} new.`;
    $('result').classList.add('on'); $('open').focus();
  });
}
$('f').addEventListener('submit', e => { e.preventDefault(); start(false); });
$('again').addEventListener('click', () => start(true));
setInterval(() => api('/api/alive'), 5000);
</script>
</body></html>"""


def _run(url: str, viewports: list, pages: int, again: bool, dark: bool = False) -> None:
    from .engine import check
    from .report import write

    try:
        # "Check again" compares only with the same page, not with a different address typed since.
        before = STATE["last"] if again and STATE.get("asked") == url else None
        report = check(url, out_dir=OUT, viewports=viewports, pages=pages, dark=dark,
                       progress=lambda m: STATE.update(log=m))
        STATE["asked"] = url
        data = write(report, before)
        STATE.update(result=data["summary"], change=data.get("compare"), last=data, error=None)
    except Exception as error:  # noqa: BLE001 - shown to the person
        STATE.update(error=f"Couldn't check that page: {str(error).splitlines()[0][:300]}", result=None)
    finally:
        STATE["running"] = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        token = parse_qs(urlparse(self.path).query).get("t", [""])[0]
        return host in ("127.0.0.1", "localhost") and secrets.compare_digest(token, TOKEN)

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data) -> None:
        self._send(200, json.dumps(data).encode(), "application/json")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if not self._ok():
            return self._send(403, b"Open looksgood from the link it printed.", "text/plain")
        STATE["seen"] = time.time()
        if path == "/":
            page = PAGE.replace("__TOKEN__", TOKEN).replace("__VERSION__", __version__)
            return self._send(200, page.encode(), "text/html; charset=utf-8")
        if path == "/api/status":
            return self._json({k: STATE.get(k) for k in ("running", "log", "result", "error", "change")})
        if path == "/api/alive":
            return self._json({"ok": True})
        if path.startswith("/report/"):
            rel = unquote(path[len("/report/"):])
            full = os.path.abspath(os.path.join(OUT, rel))
            if not full.startswith(os.path.abspath(OUT) + os.sep) or not os.path.isfile(full):
                return self._send(404, b"Not found", "text/plain")
            kind = "text/html; charset=utf-8" if full.endswith(".html") else "image/png" if full.endswith(".png") \
                else "application/json"
            with open(full, "rb") as f:
                body = f.read()
            if full.endswith(".html"):  # images in the report need the token too
                body = body.replace(b'.png"', f'.png?t={TOKEN}"'.encode())
            return self._send(200, body, kind)
        self._send(404, b"Not found", "text/plain")

    def do_POST(self) -> None:
        if not self._ok() or urlparse(self.path).path != "/api/check":
            return self._send(403, b"Forbidden", "text/plain")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(max(0, min(length, 10000))) or b"{}")
            url = str(data.get("url", "")).strip()
            pages = max(1, min(int(data.get("pages") or 1), 30))
        except (ValueError, TypeError, AttributeError):
            return self._send(400, b"Bad request", "text/plain")
        if STATE["running"] or not url:
            return self._json({"started": False})
        STATE.update(running=True, log="Opening the page…", error=None)
        threading.Thread(target=_run, args=(url, data.get("viewports") or None, pages, bool(data.get("again")),
                                            bool(data.get("dark"))), daemon=True).start()
        self._json({"started": True})


def main(argv: list[str] | None = None) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    link = f"http://127.0.0.1:{server.server_address[1]}/?t={TOKEN}"
    print(f"looksgood is open in your browser: {link}\nClose this window to quit.", file=sys.stderr)
    if os.environ.get("LOOKSGOOD_NO_BROWSER") != "1":
        webbrowser.open(link)

    def watchdog() -> None:  # quit when the page has been closed for a while (the .exe has no window)
        while True:
            time.sleep(10)
            if not STATE["running"] and time.time() - STATE["seen"] > 90:
                server.shutdown()
                return

    if getattr(sys, "frozen", False):
        threading.Thread(target=watchdog, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
