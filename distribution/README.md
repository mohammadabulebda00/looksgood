# Distribution

## Microsoft Store (MSIX)

`store/package.py` wraps the tested EXE in an MSIX. Local preview, not for submission:

```powershell
python distribution/store/package.py --preview --exe dist/looksgood.exe --output msix
```

The **Store package** workflow does the same on GitHub. For `final` mode set these repository variables from
Partner Center → Product identity: `STORE_IDENTITY_NAME`, `STORE_PUBLISHER`, `STORE_PUBLISHER_DISPLAY_NAME`,
`STORE_DISPLAY_NAME`. Raise the version for every new submission.

## SignPath Foundation (signed EXE)

Signing is off unless the repository variable `SIGNPATH_ENABLED` is `true`. After acceptance set
`SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_POLICY_SLUG`, `SIGNPATH_ARTIFACT_SLUG`,
`SIGNPATH_CERT_SUBJECT` (the full certificate subject) and the secret `SIGNPATH_API_TOKEN`.

Add the trusted build system "GitHub.com" to the SignPath project and use [signpath.xml](signpath.xml) as its artifact
configuration. Approve each signing request in SignPath within four hours, or the release run stops.
After the first signed release, remove the "unsigned" statements from `README.md`, `CODE_SIGNING.md` and `RELEASE.md`.
