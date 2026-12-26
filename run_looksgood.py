"""Entry point for the Windows app (PyInstaller)."""

import sys

from looksgood.__main__ import main

if __name__ == "__main__":
    if sys.argv[1:2] == ["--self-test"]:
        from release_check import run
        sys.exit(run())
    sys.exit(main())
