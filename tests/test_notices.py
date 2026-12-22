"""GeoGebra attribution dates and the notice synchronization script."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_notices.py"


def _run(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_repository_notices_are_valid() -> None:
    done = _run("--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "GeoGebra notices OK" in done.stdout


def test_update_rewrites_every_derived_date(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("check_notices", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for relative in (*module.DERIVED_FILES, *module.NOTICE_COPIES, module.LICENSE,
                     module.EUPL, *module.PACKAGE_LICENSES, module.PYPROJECT):
        source = ROOT / relative
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    done = _run("--root", str(tmp_path), "--update", "--date", "2030-01-02")
    assert done.returncode == 0, done.stdout + done.stderr
    for relative in module.DERIVED_FILES:
        assert "modified 2030-01-02" in (tmp_path / relative).read_text(encoding="utf-8")
    assert "Latest modification: 2030-01-02." in (
        tmp_path / module.NOTICE
    ).read_text(encoding="utf-8")

    done = _run("--root", str(tmp_path), "--check")
    assert done.returncode == 0, done.stdout + done.stderr
