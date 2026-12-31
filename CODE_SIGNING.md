# Code signing policy

**Current status: releases are not signed yet.** An application to the SignPath Foundation is being prepared and has
not been approved. Verify downloads with the `SHA256SUMS.txt` attached to each release.

Once the project is accepted, signed releases will carry this attribution:

> Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/)

## Team roles

looksgood is maintained by one person.

| Role | Responsibility | Member |
| --- | --- | --- |
| Author | May change the source code | [Mohammad Abu Lebda](https://github.com/mohammadabulebda00) |
| Reviewer | Reviews every change proposed by anyone else before it is merged | [Mohammad Abu Lebda](https://github.com/mohammadabulebda00) |
| Approver | Approves each signing request by hand | [Mohammad Abu Lebda](https://github.com/mohammadabulebda00) |

Every team member must use multi-factor authentication for GitHub and SignPath before any release is signed.

## What is signed

- Only `looksgood.exe`, built from a `v*` tag of [this repository](https://github.com/mohammadabulebda00/looksgood) by
  [the release workflow](.github/workflows/release.yml) on GitHub-hosted runners.
- The product name is `looksgood` and the product version matches the tag
  ([artifact configuration](distribution/signpath.xml)).
- Third-party open source components inside the executable are not signed on their own behalf.
- If signing is enabled and fails, nothing is published. There is no fallback to an unsigned file.

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. See the [privacy policy](PRIVACY.md).

## Third-party components

Playwright and its Node.js driver (Apache-2.0 / MIT), Pillow (MIT-CMU), MCP Python SDK (MIT). The Python runtime (PSF) and the PyInstaller bootloader (GPL-2.0 with its distribution exception) are
included in the executable, as are Microsoft Visual C++ runtime libraries shipped with them.
