# looksgood

[Windows x64 · looksgood.exe](https://github.com/mohammadabulebda00/looksgood/releases/latest/download/looksgood.exe) · [Release notes](https://github.com/mohammadabulebda00/looksgood/releases/latest) · [SHA-256](https://github.com/mohammadabulebda00/looksgood/releases/latest/download/SHA256SUMS.txt)

[Microsoft Store](https://apps.microsoft.com/detail/9PM4J3XZDD06) (in review: the page opens once Microsoft approves the app)

**Your AI agent says the page looks good. Make it prove it.**

looksgood opens your site in a real browser on a phone, a tablet and a desktop, and measures what is actually broken: text overflowing the screen, text on top of text, cut-off labels, faint colours, buttons too small to tap, broken images and links, Arabic or Hebrew pages laid out backwards. Every issue comes with a boxed close-up screenshot, a CSS selector and the HTML, so your coding agent can find it, fix it, and check again.

Works with **Claude Code, Codex, Cursor, Windsurf, Gemini CLI** and any agent that speaks MCP or runs a command. There is also a one-click app for people who don't use a terminal.

[![Tests](https://github.com/mohammadabulebda00/looksgood/actions/workflows/tests.yml/badge.svg)](https://github.com/mohammadabulebda00/looksgood/actions/workflows/tests.yml)
[![Download](https://img.shields.io/github/v/release/mohammadabulebda00/looksgood?label=Download%20for%20Windows)](https://github.com/mohammadabulebda00/looksgood/releases/latest)

![An agent claims a pricing page looks good on phones; looksgood scores it 40/100 with sideways scrolling, overlapping and cut-off text; the agent fixes 14 issues and a recheck scores 100](docs/looksgood.gif)

*The GIF replays a real run: the scores, issues and screenshots are what looksgood reported on a demo page before and after the fixes.*

## Why

Coding agents build pages fast and then say "Done, it looks good". They rarely open the page on a 390px phone, and a quick screenshot doesn't show that the pricing card sticks out by 310px, that the grey subtitle has a 1.9:1 contrast ratio, or that two headings sit on top of each other. looksgood measures those things, so "looks good" becomes something the agent has to show.

## Use it from your agent

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Google Chrome or Microsoft Edge (looksgood uses the browser you already have).

**Claude Code**

```bash
claude mcp add looksgood -- uvx --from git+https://github.com/mohammadabulebda00/looksgood looksgood mcp
```

**Codex** (`~/.codex/config.toml`)

```toml
[mcp_servers.looksgood]
command = "uvx"
args = ["--from", "git+https://github.com/mohammadabulebda00/looksgood", "looksgood", "mcp"]
```

**Cursor, Windsurf, Claude Desktop and others** (their MCP JSON file)

```json
{
  "mcpServers": {
    "looksgood": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/mohammadabulebda00/looksgood", "looksgood", "mcp"]
    }
  }
}
```

Then ask: *"Check localhost:5173 with looksgood and fix everything it finds."*

| Tool | What the agent gets |
| --- | --- |
| `check_site` | score, errors and warnings for a URL, localhost dev server or `.html` file, on phone, tablet and desktop; can follow links across the site |
| `show_issue` | the close-up screenshots of one issue, boxed and numbered, plus its selector and HTML |
| `show_page` | the whole page with every issue marked |
| `recheck` | runs the same check again and says what got fixed, what is still there, and what is new |

**Agent skill.** [`skills/looksgood/SKILL.md`](skills/looksgood/SKILL.md) teaches the check, fix, recheck loop and how to fix each kind of issue properly (no `overflow-x: hidden` cover-ups). Copy the folder into `~/.claude/skills/` for Claude Code, or into your agent's skills folder. Agents without MCP can run the command line instead; the skill explains how.

## On Glama

looksgood is listed on [Glama](https://glama.ai/mcp/servers/mohammadabulebda00/looksgood), where you can browse its details and quality score.

## Use it without a terminal

1. Download **looksgood.exe** from the [latest release](https://github.com/mohammadabulebda00/looksgood/releases/latest). One file, no install, no Python.
2. Open it. A page opens in your browser.
3. Paste your site's address and press **Check it**. You get a score and a report with every problem marked on the screenshot. After you change the site, press **Check again** to see what got fixed.

The EXE is unsigned. Verify its SHA-256 checksum before opening it. Each release lists the SHA-256 checksum of the file, and the file is built from this repository by [GitHub Actions](.github/workflows/release.yml).

![The looksgood report: score 34, filters for errors, warnings and screen sizes, and a boxed close-up of a card sticking out of a phone screen](docs/report.webp)

## Command line

```bash
uvx --from git+https://github.com/mohammadabulebda00/looksgood looksgood https://your-site.com
```

or `pip install git+https://github.com/mohammadabulebda00/looksgood`, then:

```bash
looksgood localhost:3000                      # one page, all three screen sizes
looksgood localhost:3000 --pages 20            # follow links and check up to 20 pages
looksgood ./dist/index.html --viewports phone  # a built file, phone only
looksgood https://your-site.com --json         # everything as JSON, for scripts and agents
looksgood URL --compare old/report.json        # what changed since an earlier report
looksgood URL --dark                           # check the dark colour scheme
looksgood URL --wait-for ".products"           # wait for content that loads later
looksgood URL --ignore small-text --ignore "low-contrast:.footer"
looksgood URL --header "Authorization: Bearer …" --auth state.json   # protected pages
looksgood ui                                   # the app, in your browser
```

The report goes to `looksgood-report/`: `report.html` to read, `report.json` for tools, and the screenshots in `shots/`.
It exits with `1` when it finds errors, so it can fail a CI build. Use `--fail-on warning` to be stricter or `--fail-on never` to only report.

## In CI (GitHub Actions)

Fail a pull request when the built page breaks on a phone. The report is attached to the run.

```yaml
- uses: mohammadabulebda00/looksgood@main
  with:
    url: dist/index.html
```

## What it checks

| Check | Severity | What it means |
| --- | --- | --- |
| Page scrolls sideways | error | the page is wider than the screen, and which elements stick out and by how much |
| Text on top of text | error | two separate pieces of text drawn over each other |
| Text cut off | error | a box too small for its text, with the rest hidden |
| Low contrast | error | below WCAG AA (4.5:1, or 3:1 for large text), with both colours |
| Broken image, link, in-page anchor, failed file | error | anything that returns an error or points nowhere |
| Right-to-left page laid out left-to-right | error | Arabic, Hebrew or Persian text without `dir="rtl"` |
| No mobile viewport | error | phones show a shrunken desktop page |
| Text too small | warning | under 12px |
| Tap target too small | warning | buttons and links under 24×24px (WCAG 2.5.8) |
| Control without a name, image without alt | warning | what screen readers can't announce |
| Heavy or oversized image | warning | over 400 KB, or far larger than it is shown |
| JavaScript error, no page language | warning | |

Issues with one cause are grouped: if one CSS rule makes 50 links too small, that is one issue "found in 50 places", because one fix solves it.

## How it works

- A real Chromium browser through [Playwright](https://playwright.dev/python/), using the installed Chrome or Edge, at 390px (phone, with touch and a mobile user agent), 820px (tablet) and 1440px (desktop).
- It scrolls each page once so lazy images load, then measures in the page itself ([`looksgood/checks.js`](looksgood/checks.js)): bounding boxes, computed styles, text ranges, contrast against the real background colour, image transfer sizes.
- Screenshots are marked with Pillow; the report is one HTML file with no outside requests.
- The MCP server uses the official Python SDK over stdio.

Everything runs on your computer. Pages are opened like a visitor would open them; nothing is sent anywhere else.

## Limits

looksgood measures; it doesn't judge taste. It can't tell you whether the design is beautiful or the copy is right. It checks pages as they load, so menus or dialogs behind a click need their own URL or a manual look. Backgrounds that are images or gradients are skipped by the contrast check rather than guessed.

## Develop

```bash
python -m venv .venv && .venv/Scripts/pip install -e .   # or .venv/bin/pip on macOS and Linux
python -m unittest discover -s tests -t . -v
```

The tests check every rule against planted problems in [`tests/pages/bad.html`](tests/pages/bad.html), a clean page that must score 100, the command line, and the MCP loop over stdio.

## Code signing policy

Releases are not signed yet. See the [code signing policy](CODE_SIGNING.md) and the [privacy policy](PRIVACY.md).

## License

MIT

### Private headers and optional exports

Custom headers apply only to the original scheme, host and port. Redirects do not inherit them.
Use a short-lived test credential. Keep reports and browser state out of public artifacts.
Run `looksgood URL --history --pdf` to create report.pdf and a local history directory.
Each run stores screenshots, a score entry in scores.jsonl and pixel differences for matching pages
and viewports after the first run. Remove old runs when no longer needed.
