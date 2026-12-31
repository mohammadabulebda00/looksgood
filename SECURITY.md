# Security policy

## Supported versions

Only the [latest release](https://github.com/mohammadabulebda00/looksgood/releases/latest) receives fixes.

## Reporting a vulnerability

Use **Security → Report a vulnerability** on [the repository](https://github.com/mohammadabulebda00/looksgood/security). If that button is not available, open an
issue that only asks for a private contact channel, with no details of the problem.

Please include the version, Windows version and steps to reproduce, using made-up files. This is a one-person project:
expect an answer within about two weeks.

## Verifying a download

Download only from this repository's releases and compare `Get-FileHash .\looksgood.exe -Algorithm SHA256` with
`SHA256SUMS.txt`. See the [code signing policy](CODE_SIGNING.md) for signature status.
