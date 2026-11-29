"""Check that the built wheel holds only the statpad package, typed, and its metadata."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wheels = sorted((ROOT / "dist").glob("statpad-*.whl"))
    if len(wheels) != 1:
        print(f"expected one wheel in dist/, found {[w.name for w in wheels]}", file=sys.stderr)
        return 1
    names = zipfile.ZipFile(wheels[0]).namelist()
    unexpected = [
        name
        for name in names
        if not name.startswith(("statpad/", "statpad-")) or "__pycache__" in name
    ]
    required = {"statpad/py.typed", "statpad/types.py", "statpad/_generated/models.py"}
    missing = required - set(names)
    if unexpected or missing:
        print(f"unexpected files: {unexpected}\nmissing files: {sorted(missing)}", file=sys.stderr)
        return 1
    print(f"{wheels[0].name}: {len(names)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
