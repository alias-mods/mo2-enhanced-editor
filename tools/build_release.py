"""Builds the release zip used for both GitHub releases and Nexus uploads.

    py tools/build_release.py            -> dist/MO2-Enhanced-Editor-<version>.zip
    py tools/build_release.py --check    -> only print the version and the file list

Archive layout (extract into the MO2 folder):
    plugins/enhanced_editor/...            the plugin package (no __pycache__ or .pyc)
    plugins/enhanced_editor/LICENSE        GPL-3.0, which must travel with the binaries/sources
    plugins/enhanced_editor/README.md

Stdlib only.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = "enhanced_editor"
SRC = ROOT / "src" / PKG
DIST = ROOT / "dist"
ARCHIVE_NAME = "MO2-Enhanced-Editor"
EXTRA = ["LICENSE", "README.md"]  # copied from the repo root into the plugin folder
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def read_version() -> str:
    text = (SRC / "version.py").read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.]+)?)"', text, re.M)
    if not m:
        raise SystemExit("version.py: no VERSION = \"X.Y.Z\" line")
    return m.group(1)


def collect() -> list[tuple[Path, str]]:
    """(file on disk, path inside the archive), sorted so builds are reproducible."""
    files = []
    for p in sorted(SRC.rglob("*")):
        if p.is_dir() or SKIP_DIRS.intersection(p.relative_to(SRC).parts) or p.suffix in SKIP_SUFFIXES:
            continue
        files.append((p, f"plugins/{PKG}/{p.relative_to(SRC).as_posix()}"))
    for name in EXTRA:
        files.append((ROOT / name, f"plugins/{PKG}/{name}"))
    return files


def build(version: str, files: list[tuple[Path, str]]) -> Path:
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{ARCHIVE_NAME}-{version}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for disk, arc in files:
            info = zipfile.ZipInfo(arc, date_time=(2020, 1, 1, 0, 0, 0))  # fixed time: same input, same zip
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, disk.read_bytes())
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="list what would be packed, write nothing")
    args = ap.parse_args(argv)

    version = read_version()
    files = collect()
    missing = [str(d) for d, _ in files if not d.is_file()]
    if missing:
        raise SystemExit("missing: " + ", ".join(missing))

    print(f"version {version}, {len(files)} files")
    for _, arc in files:
        print("  " + arc)
    if not args.check:
        out = build(version, files)
        print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
