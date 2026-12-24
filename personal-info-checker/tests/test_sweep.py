"""Tests for the PII check in scripts/sweep.sh, run on synthetic sources."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from src import config as cfg

from .test_validate_harness import _BASH, REPO_ROOT

pytestmark = pytest.mark.skipif(_BASH is None, reason="bash is required")


def _sweep(root: Path, source: str) -> str:
    """Run the sweep on a project whose only module is ``source``."""
    for folder in ("scripts", "src/checkers", "bin"):
        (root / folder).mkdir(parents=True)
    shutil.copy(REPO_ROOT / "scripts" / "sweep.sh", root / "scripts")
    (root / "src" / "module.py").write_text(source, encoding="utf-8")
    # The lint step is not under test.
    uv = root / "bin" / "uv"
    uv.write_text("#!/bin/sh\nexit 0\n")
    uv.chmod(0o755)
    env = os.environ | {"PATH": f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    script = str(root / "scripts" / "sweep.sh").replace("\\", "/")
    result = subprocess.run(
        [_BASH, script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
    )
    assert "Golden principles" in result.stdout
    return result.stdout


@pytest.mark.parametrize(
    "argument",
    [
        f'row["{cfg.COL_EMPLOYEE_ID}"]',
        f"row['{cfg.COL_IP}']",
        f'row["{cfg.COL_DOWNLOAD_REASON}"]',
        "row[cfg.COL_EMPLOYEE_ID]",
        "row[cfg.COL_IP]",
        "row[cfg.COL_DOWNLOAD_REASON]",
        '"IP: %s", ip',
        'f"IP {ip}"',
        '"IP주소: %s", ip',
        '"사용자ID: %s", user',
    ],
)
def test_personal_column_in_a_log_call_is_a_finding(tmp_path, argument):
    assert "[gp3-pii]" in _sweep(tmp_path, f"logger.warning({argument})\n")


def test_root_logger_call_is_checked(tmp_path):
    source = f'logging.warning(row["{cfg.COL_DOWNLOAD_REASON}"])\n'

    assert "[gp3-pii]" in _sweep(tmp_path, source)


def test_masked_warning_of_the_login_checker_is_clean(tmp_path):
    source = (REPO_ROOT / "src" / "checkers" / "login_checker.py").read_text(
        encoding="utf-8"
    )
    assert "logger.warning(\"Skipping malformed IP '***'" in source

    assert "[gp3-pii]" not in _sweep(tmp_path, source)
