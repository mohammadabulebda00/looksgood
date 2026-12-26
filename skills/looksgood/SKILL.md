---
name: looksgood
description: Check a web page in a real browser on phone, tablet and desktop before saying it looks good, and fix what is broken - sideways scroll, elements off screen, overlapping or cut-off text, low contrast, tiny text or tap targets, broken images and links, missing alt or names, RTL mistakes, failed requests. Use after building or changing any web page, component or site, when the user asks whether a page works on mobile, or before claiming a UI task is done.
---

# looksgood: prove the page looks good

Don't tell the user a page looks good until looksgood says so. It measures, in a real browser, what a
screenshot glance misses.

## Run it

Use the MCP tools if the `looksgood` server is connected: `check_site`, `show_issue`, `show_page`, `recheck`.

Otherwise run the command line (needs [uv](https://docs.astral.sh/uv/) and Chrome or Edge):

```bash
uvx --from git+https://github.com/mohammadabulebda00/looksgood looksgood <url> --json --fail-on never
```

`<url>` can be `http://localhost:5173` (start the dev server first), a deployed address, or a built
`.html` file. Add `--pages 10` to follow links across the site, `--dark` for the dark theme, and
`--wait-for "<selector>"` when content loads after the page does. The report is in `looksgood-report/`:
`report.json` for you, `report.html` for the user, and close-up PNGs of every issue in `shots/`.

## The loop

1. Check the page. Read the summary: score, errors, warnings.
2. Fix errors first. For each one, look at its close-up (`show_issue`, or the PNG in `issue.shots`),
   then find it in the source with `selector` and `snippet`. Fix the cause, not the symptom:
   - **horizontal-scroll / overflowing-element**: a fixed width, `min-width`, long unbroken text, or a
     wide image. Use `max-width: 100%`, flexible grids, `flex-wrap`, `overflow-wrap: anywhere`.
     Never hide it with `overflow-x: hidden` on body.
   - **overlapping-text**: absolute positioning or negative margins. Put the pieces back in the flow.
   - **clipped-text**: a fixed height or width on a text box. Let it grow, or truncate on purpose with
     `text-overflow: ellipsis` and a full label in `title`.
   - **low-contrast**: darken the text or lighten the background until it passes (4.5:1, or 3:1 for
     large text). The issue gives both colours.
   - **small-tap-target**: at least 24×24px; 44×44px is better on phones. Padding works.
   - **rtl-missing**: `dir="rtl"` on `<html>`, and logical CSS (`margin-inline-start`, not `margin-left`).
   - **broken-link / broken-anchor / broken-image / failed-request**: fix the path or remove the link.
3. Recheck (`recheck`, or the command again with `--compare looksgood-report/report.json` copied
   somewhere first). It lists what got fixed, what is still there, and anything new you broke.
4. Repeat until there are no errors. Then deal with warnings that matter to the user.
5. Tell the user the score before and after, what you fixed, and what is left. Point them to
   `report.html` if they want to see it.

## Limits

It measures layout, text and links. It can't judge taste: whether the design is good, the copy is
right, or the brand is consistent. It checks the page as it loads; states behind clicks (menus,
dialogs) need their own URL or a manual look.
