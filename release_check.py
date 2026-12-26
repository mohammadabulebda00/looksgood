"""Exercise the packaged application using disposable fixtures only."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import traceback


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_package(root, gui):
    import threading
    from http.client import HTTPConnection
    from looksgood import ui
    from looksgood.engine import check
    from looksgood.report import export, write

    with ui.ThreadingHTTPServer(("127.0.0.1", 0), ui.Handler) as server:
        worker = threading.Thread(target=server.handle_request, daemon=True)
        worker.start()
        client = HTTPConnection(*server.server_address, timeout=10)
        client.request("GET", "/?t=" + ui.TOKEN)
        response = client.getresponse()
        require(response.status == 200 and b"looksgood" in response.read(), "Local UI failed")
        client.close()
        worker.join(10)
    page = root / "sample.html"
    page.write_text('<html lang="en"><title>Fixture</title><body><a href="#missing">test</a></body></html>',
                    encoding="utf-8")
    report = check(str(page), out_dir=str(root), viewports=["phone", "desktop"])
    require(len(report.screenshots) == 2, "Missing screenshots")
    require(any(i.rule == "broken-anchor" for i in report.issues), "Broken link not detected")
    write(report)
    export(report, True, True)
    require((root / "report.pdf").read_bytes().startswith(b"%PDF"), "PDF export failed")
    require((root / "report.json").is_file(), "JSON export failed")


def run(gui=None):
    try:
        from looksgood import __version__
        if len(sys.argv) == 3:
            require("v" + __version__ == sys.argv[2], "Version does not match the release tag")
        with TemporaryDirectory() as directory:
            check_package(Path(directory).resolve(), gui)
    except Exception:
        if sys.stderr is not None:
            traceback.print_exc()
        return 1
    return 0
