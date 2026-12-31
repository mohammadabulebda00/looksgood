"""Build an unsigned Microsoft Store MSIX or an explicitly marked local preview."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from xml.etree import ElementTree
import zipfile

HERE = Path(__file__).resolve().parent
EXE = "looksgood.exe"


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--identity", type=Path, help="JSON with exact Partner Center values")
    args = parser.parse_args()
    config = json.loads((HERE / "preview.json" if args.preview else args.identity).read_text("utf-8-sig"))
    fields = dict(IDENTITY="identity", PUBLISHER="publisher", OWNER="publisherDisplayName",
                  DISPLAY="displayName", VERSION="version")
    for field in fields.values():
        if not isinstance(config.get(field), str) or not config[field].strip() or config[field] != config[field].strip():
            parser.error("Missing or invalid " + field)
    if not args.preview and (config["identity"].lower().startswith("preview.") or
                             "Local Preview" in (config["publisherDisplayName"], config["publisher"][3:])):
        parser.error("Preview identities cannot be submitted")
    if not re.fullmatch(r"[A-Za-z0-9.-]{3,50}", config["identity"]) or not config["publisher"].startswith("CN="):
        parser.error("Use the package identity name and publisher from Product identity")
    version = config["version"]
    if not re.fullmatch(r"[1-9][0-9]{0,4}\.[0-9]{1,5}\.[0-9]{1,5}\.0", version) or max(map(int, version.split("."))) > 65535:
        parser.error("Use a four-part Store version ending in .0")
    if args.exe.name != EXE:
        parser.error("Expected " + EXE)
    with args.exe.open("rb") as stream:
        stream.seek(60)
        stream.seek(struct.unpack("<I", stream.read(4))[0])
        if stream.read(6) != b"PE\x00\x00\x64\x86":
            parser.error("A Windows x64 executable is required")
    sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
    tool = shutil.which("makeappx.exe") or next(iter(sorted(sdk.glob("10.*/x64/makeappx.exe"), reverse=True)), None)
    if not tool:
        parser.error("Install MakeAppx from the Windows SDK")
    template = (HERE / "manifest.xml").read_text("utf-8")
    manifest = re.sub(r"@([A-Z]+)@", lambda m: escape(config[fields[m[1]]], {'"': "&quot;"}), template)
    ElementTree.fromstring(manifest)
    prefix = "PREVIEW-DO-NOT-SUBMIT-" if args.preview else ""
    args.output.mkdir(parents=True, exist_ok=True)
    final = args.output.resolve() / f"{prefix}{EXE[:-4]}-{version}-x64.msix"
    with TemporaryDirectory(dir=args.output.resolve()) as tmp:
        root = Path(tmp) / "package"
        root.mkdir()
        shutil.copyfile(args.exe, root / EXE)
        shutil.copyfile(HERE.parents[1] / "LICENSE", root / "LICENSE.txt")
        shutil.copytree(HERE / "assets", root / "Assets")
        (root / "AppxManifest.xml").write_text(manifest, encoding="utf-8")
        result = Path(tmp) / "build.msix"
        subprocess.run([str(tool), "pack", "/d", str(root), "/p", str(result), "/o"], check=True)
        with zipfile.ZipFile(result) as archive:
            if archive.testzip() or not {"AppxManifest.xml", "AppxBlockMap.xml", EXE} <= set(archive.namelist()):
                raise ValueError("Incomplete package")
            for path in root.rglob("*"):
                if path.is_file() and path.read_bytes() != archive.read(path.relative_to(root).as_posix()):
                    raise ValueError("Unexpected payload: " + path.name)
        result.replace(final)
    final.with_suffix(".sha256").write_text(hashlib.sha256(final.read_bytes()).hexdigest() + "  " + final.name + "\n", newline="\n")
    print(final)


if __name__ == "__main__":
    build()
