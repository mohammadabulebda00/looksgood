import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = os.path.join(ROOT, "tests", "pages")

from looksgood.engine import check, compare  # noqa: E402
from looksgood.report import write  # noqa: E402


def rules(report):
    return {i.rule for i in report.issues}


class OptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.page = os.path.join(PAGES, "hidden.html")

    def test_hidden_on_purpose_is_not_a_problem(self):
        report = check(self.page, out_dir=self.tmp, viewports=["phone"])
        self.assertEqual([(i.rule, i.selector) for i in report.issues], [])

    def test_screenshot_covers_a_tall_page(self):
        from PIL import Image

        report = check(self.page, out_dir=self.tmp, viewports=["phone"])
        [shot] = report.screenshots
        with Image.open(shot.path) as image:
            self.assertEqual(image.size, (390, 12000))

    def test_dark_mode_and_ignore(self):
        dark = check(self.page, out_dir=self.tmp, viewports=["phone"], dark=True)
        self.assertIn("low-contrast", rules(dark))
        quiet = check(self.page, out_dir=self.tmp, viewports=["phone"], dark=True, ignore=["low-contrast:note"])
        self.assertNotIn("note", " ".join(i.selector or "" for i in quiet.issues))
        none = check(self.page, out_dir=self.tmp, viewports=["phone"], dark=True, ignore=["low-contrast"])
        self.assertNotIn("low-contrast", rules(none))

    def test_missing_file_is_a_clear_error(self):
        with self.assertRaises(ValueError):
            check("./no-such-page.html", out_dir=self.tmp)


class CheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.bad = check(os.path.join(PAGES, "bad.html"), out_dir=os.path.join(cls.tmp, "bad"))
        cls.data = write(cls.bad)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_finds_every_planted_problem(self):
        found = rules(self.bad)
        for rule in ("horizontal-scroll", "overflowing-element", "overlapping-text", "clipped-text", "low-contrast",
                     "broken-image", "broken-anchor", "small-text", "small-tap-target", "missing-name",
                     "missing-alt", "missing-lang"):
            self.assertIn(rule, found)

    def test_sideways_scroll_only_on_the_phone(self):
        [scroll] = [i for i in self.bad.issues if i.rule == "horizontal-scroll"]
        self.assertEqual(scroll.viewports, ["phone"])

    def test_contrast_gives_both_colours(self):
        [low] = [i for i in self.bad.issues if i.rule == "low-contrast"]
        self.assertEqual((low.details["color"], low.details["background"]), ("#b5b5b5", "#f6f6f6"))
        self.assertLess(low.details["ratio"], 4.5)

    def test_same_cause_is_one_issue(self):
        small = [i for i in self.bad.issues if i.rule == "small-text"]
        self.assertEqual(len(small), 1)
        self.assertEqual(small[0].count, 3)

    def test_report_files_and_closeups(self):
        out = self.bad.out_dir
        self.assertTrue(os.path.isfile(os.path.join(out, "report.html")))
        saved = json.load(open(os.path.join(out, "report.json"), encoding="utf-8"))
        self.assertEqual(saved["summary"]["score"], self.bad.score)
        overlap = next(i for i in saved["issues"] if i["rule"] == "overlapping-text")
        self.assertTrue(overlap["shots"])
        for path in overlap["shots"].values():
            self.assertTrue(os.path.isfile(path))

    def test_clean_page_scores_100(self):
        good = check(os.path.join(PAGES, "good.html"), out_dir=os.path.join(self.tmp, "good"))
        self.assertEqual((good.score, good.issues), (100, []))

    def test_page_rules(self):
        old = check(os.path.join(PAGES, "no-viewport.html"), out_dir=os.path.join(self.tmp, "nv"), viewports=["phone"])
        self.assertEqual(rules(old), {"missing-viewport"})
        arabic = check(os.path.join(PAGES, "arabic.html"), out_dir=os.path.join(self.tmp, "ar"), viewports=["phone"])
        self.assertEqual(rules(arabic), {"rtl-missing"})

    def test_compare_after_a_fix(self):
        site = os.path.join(self.tmp, "site.html")
        html = open(os.path.join(PAGES, "bad.html"), encoding="utf-8").read()
        with open(site, "w", encoding="utf-8") as f:
            f.write(html.replace("color: #b5b5b5", "color: #555"))
        after = check(site, out_dir=os.path.join(self.tmp, "after"))
        # Same page content at another path: compare by rule and place, not by address.
        before = json.loads(json.dumps(self.data).replace(self.bad.url, after.url))
        change = compare(before, after)
        self.assertEqual([f["rule"] for f in change["fixed"]], ["low-contrast"])
        self.assertEqual(change["new"], [])
        self.assertGreater(change["score_after"], change["score_before"])


class CommandLineTests(unittest.TestCase):
    def test_exit_codes_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            run = lambda page, *a: subprocess.run(
                [sys.executable, "-m", "looksgood", os.path.join(PAGES, page), "--out", d, "--viewports", "phone", *a],
                cwd=ROOT, capture_output=True)
            bad = run("bad.html", "--json")
            self.assertEqual(bad.returncode, 1, bad.stderr)
            data = json.loads(bad.stdout.decode("utf-8"))
            self.assertGreater(data["summary"]["errors"], 0)
            self.assertEqual(run("good.html").returncode, 0)
            self.assertEqual(run("bad.html", "--fail-on", "never").returncode, 0)


class McpTests(unittest.TestCase):
    def test_check_show_recheck(self):
        from mcp import Client, StdioServerParameters

        with tempfile.TemporaryDirectory() as d:
            site = os.path.join(d, "site.html")
            shutil.copy(os.path.join(PAGES, "bad.html"), site)
            params = StdioServerParameters(command=sys.executable, args=["-m", "looksgood", "mcp"], cwd=ROOT,
                                           env=dict(os.environ, TEMP=d, TMP=d, TMPDIR=d))

            async def talk():
                async with Client(params) as c:
                    names = sorted(t.name for t in (await c.list_tools()).tools)
                    self.assertEqual(names, ["check_site", "recheck", "show_issue", "show_page"])
                    first = (await c.call_tool("check_site", {"url": site, "viewports": ["phone"],
                                                              "check_links": False})).structured_content
                    self.assertGreater(first["summary"]["errors"], 0)
                    shown = await c.call_tool("show_issue", {"id": 1})
                    self.assertEqual(shown.content[0].type, "text")
                    with open(site, encoding="utf-8") as f:
                        html = f.read()
                    with open(site, "w", encoding="utf-8") as f:
                        f.write(html.replace("min-width: 300px", "min-width: 0"))
                    again = (await c.call_tool("recheck", {})).structured_content
                    fixed = [f["rule"] for f in again["changes"]["fixed"]]
                    self.assertIn("horizontal-scroll", fixed)
                    missing = await c.call_tool("show_issue", {"id": 999})
                    self.assertTrue(missing.is_error)

            asyncio.run(talk())


if __name__ == "__main__":
    unittest.main()
