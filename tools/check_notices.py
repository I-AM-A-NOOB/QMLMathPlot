#!/usr/bin/env python3
"""Keep GeoGebra-derived notices and modification dates in sync.

The release workflow runs ``--check`` before building. Before committing a release, run
``--update`` (optionally with ``--date YYYY-MM-DD``) so every derived source file, and the
central notice, carries the date of the change being released.

    python tools/check_notices.py --check
    python tools/check_notices.py --update --date 2026-12-19

The script uses only the standard library; it is deliberately independent of the package
runtime and of SymPy/Qt.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Files that contain translated/ported GeoGebra code. Keep in sync with
#: ``THIRD_PARTY_NOTICES.md`` (the check verifies both directions).
DERIVED_FILES = (
    "packages/qmlmathplot/src/qmlmathplot/ggb_path.py",
    "packages/qmlmathplot/src/qmlmathplot/curveplotter.py",
    "packages/qmlmathplot/src/qmlmathplot/calc/interval.py",
    "packages/qmlmathplot/src/qmlmathplot/calc/interval_reference.py",
    "packages/qmlmathplot/src/qmlmathplot/calc/ggb_eligibility.py",
    "packages/qmlmathplot/src/qmlmathplot/calc/ggb_compute.py",
    "packages/qmlmathplot/src/qmlmathplot/calc/ggb_reference.py",
    "packages/qmlmathplot/src/qmlmathplot/shaders/interval_lib.glsl",
    "packages/qmlmathplot/src/qmlmathplot/shaders/path_state.glsl",
    "packages/qmlmathplot/src/qmlmathplot/shaders/interval_path.comp",
    "packages/qmlmathplot3d/src/qmlmathplot3d/implicit.py",
    "packages/qmlmathplot3d/src/qmlmathplot3d/curves.py",
    "packages/qmlmathplot3d/src/qmlmathplot3d/quadrics.py",
)
NOTICE = "THIRD_PARTY_NOTICES.md"
NOTICE_COPIES = (
    NOTICE,
    "packages/qmlmathplot/THIRD_PARTY_NOTICES.md",
    "packages/qmlmathplot3d/THIRD_PARTY_NOTICES.md",
)
LICENSE = "LICENSE"
EUPL = "LICENSES/EUPL-1.2.txt"
PACKAGE_LICENSES = tuple(
    f"packages/{package}/{relative}"
    for package in ("qmlmathplot", "qmlmathplot-core", "qmlmathplot3d")
    for relative in (LICENSE, EUPL)
)
PYPROJECT = "packages/qmlmathplot/pyproject.toml"
DATE_RE = re.compile(r"\bmodified (?:in )?\d{4}(?:-\d{2}-\d{2})?\b")
MODIFIED_RE = re.compile(r"\bmodified (\d{4}-\d{2}-\d{2})\b")
LATEST_RE = re.compile(r"(?m)^Latest modification: \d{4}-\d{2}-\d{2}\.$")
LATEST_INLINE_RE = re.compile(r"Latest modification: \d{4}-\d{2}-\d{2}\.")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _validate_date(value: str) -> str:
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        raise SystemExit(f"invalid date {value!r}; expected YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise SystemExit(f"invalid date {value!r}; expected YYYY-MM-DD")
    return value


def _check(root: Path) -> list[str]:
    errors: list[str] = []
    for relative in (NOTICE, LICENSE, EUPL):
        if not (root / relative).is_file():
            errors.append(f"missing required file: {relative}")
    notice_path = root / NOTICE
    notice = notice_path.read_text(encoding="utf-8") if notice_path.is_file() else ""
    for relative in NOTICE_COPIES[1:]:
        if not (root / relative).is_file():
            errors.append(f"missing notice copy: {relative}")
        elif (root / relative).read_text(encoding="utf-8") != notice:
            errors.append(f"{relative} differs from {NOTICE}")
    for relative in PACKAGE_LICENSES:
        canonical = root / (LICENSE if relative.endswith("LICENSE") else EUPL)
        target = root / relative
        if not target.is_file():
            errors.append(f"missing packaged licence copy: {relative}")
        elif canonical.is_file() and target.read_bytes() != canonical.read_bytes():
            errors.append(f"{relative} differs from the root licence file")
    for relative in DERIVED_FILES:
        if not (root / relative).is_file():
            errors.append(f"missing derived file: {relative}")
        if relative not in notice:
            errors.append(f"{NOTICE} does not list {relative}")
    for phrase in (
        "Copyright (c) GeoGebra GmbH",
        "EUPL 1.2",
        "non-commercial purposes only",
        "Latest modification:",
    ):
        if phrase not in notice:
            errors.append(f"{NOTICE} is missing {phrase!r}")

    dates: list[str] = []
    for relative in DERIVED_FILES:
        path = root / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        head = text[:1200]
        for required in (
            "SPDX-FileCopyrightText: GeoGebra GmbH",
            "SPDX-License-Identifier: GPL-3.0-only",
            "Portions derived from GeoGebra",
            "EUPL-1.2",
        ):
            if required not in head:
                errors.append(f"{relative}: missing notice {required!r}")
        match = MODIFIED_RE.search(head)
        if match is None:
            errors.append(f"{relative}: missing exact 'modified YYYY-MM-DD' date")
        else:
            try:
                _validate_date(match.group(1))
            except SystemExit as exc:
                errors.append(f"{relative}: {exc}")
            dates.append(match.group(1))

    latest = LATEST_INLINE_RE.search(notice)
    if latest is None:
        errors.append(f"{NOTICE}: missing 'Latest modification: YYYY-MM-DD.'")
    elif dates and latest.group(0).split()[-1][:-1] < max(dates):
        errors.append(
            f"{NOTICE}: latest modification date is older than a derived file "
            f"({max(dates)})"
        )

    pyproject = root / PYPROJECT
    if pyproject.is_file():
        try:
            project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
            license_files = project.get("license-files", [])
            for required in (LICENSE, EUPL, NOTICE):
                if required not in license_files:
                    errors.append(f"{PYPROJECT} license-files is missing {required}")
        except (KeyError, tomllib.TOMLDecodeError) as exc:
            errors.append(f"cannot read {PYPROJECT} license-files: {exc}")
    else:
        errors.append(f"missing {PYPROJECT}")
    return errors


def _update(root: Path, date: str) -> None:
    _validate_date(date)
    for relative in DERIVED_FILES:
        path = root / relative
        if not path.is_file():
            raise SystemExit(f"missing derived file: {relative}")
        text = _read(path)
        updated, count = DATE_RE.subn(f"modified {date}", text, count=1)
        if count != 1:
            raise SystemExit(f"{relative}: expected one 'modified ...' notice")
        _write(path, updated)
    for relative in NOTICE_COPIES:
        notice_path = root / relative
        if not notice_path.is_file():
            raise SystemExit(f"missing {relative}")
        notice = _read(notice_path)
        if LATEST_RE.search(notice):
            notice = LATEST_RE.sub(f"Latest modification: {date}.", notice, count=1)
        else:
            raise SystemExit(f"{relative}: missing 'Latest modification: YYYY-MM-DD.'")
        _write(notice_path, notice)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify notices (default)")
    mode.add_argument("--update", action="store_true", help="rewrite modification dates")
    parser.add_argument("--date", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.update:
        if args.date is None:
            parser.error("--update requires --date YYYY-MM-DD")
        _update(root, args.date)
        print(f"updated GeoGebra modification dates to {args.date}")
    else:
        errors = _check(root)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"GeoGebra notices OK ({len(DERIVED_FILES)} derived files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
