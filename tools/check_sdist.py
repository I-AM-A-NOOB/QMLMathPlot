#!/usr/bin/env python3
"""Fail if an sdist uses GNU-style tar headers instead of PAX/POSIX headers.

PyPI is moving to requiring PAX source distributions.  The first tar block is enough to
distinguish GNU (`ustar  ` magic) from POSIX/PAX (`ustar\\0` magic, optionally with an `x`
extended header).  Run this on every built ``*.tar.gz`` before upload.
"""
from __future__ import annotations

import gzip
import sys
from pathlib import Path


def check(path: Path) -> str | None:
    with gzip.open(path, "rb") as stream:
        header = stream.read(512)
    if len(header) < 512:
        return f"{path}: truncated tar header"
    magic = header[257:265]
    typeflag = header[156:157]
    if magic.startswith(b"ustar  "):
        return f"{path}: GNU tar header (ustar '  '); rebuild with uv_build>=0.14"
    if not magic.startswith(b"ustar\x00") and typeflag not in (b"x", b"g"):
        return f"{path}: not a POSIX/PAX tar header (magic={magic!r})"
    return None


def main(paths: list[str]) -> int:
    if not paths:
        print("usage: check_sdist.py dist/*.tar.gz", file=sys.stderr)
        return 2
    failed = False
    for name in paths:
        path = Path(name)
        if not path.is_file():
            print(f"error: {path}: no such file", file=sys.stderr)
            failed = True
            continue
        error = check(path)
        if error:
            print(f"error: {error}", file=sys.stderr)
            failed = True
        else:
            print(f"PAX/POSIX sdist OK: {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
