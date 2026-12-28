"""obs-monitor's EMCPy requirement: the tested commit, a warning for another one, a clear import error."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path
from unittest.mock import patch

from obs_monitor.plotting import figures
from obs_monitor.plotting.figures import EMCPY_COMMIT

ROOT = Path(__file__).resolve().parents[3]


def _import_figures(code_before: str = "", extra_path: Path | None = None) -> subprocess.CompletedProcess:
    """Import figures in a fresh interpreter (the check runs at import), after ``code_before``."""
    paths = ([str(extra_path)] if extra_path else []) + [str(ROOT / "src")]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths))
    return subprocess.run([sys.executable, "-c", code_before + "\nimport obs_monitor.plotting.figures"], env=env,
                          capture_output=True, text=True)


def _pip_recorded(commit: str) -> str:
    """Code that makes pip's record say EMCPy was installed from git at ``commit``."""
    record = json.dumps({"url": "https://github.com/NOAA-EMC/emcpy.git", "vcs_info": {"commit_id": commit}})
    return ("import importlib.metadata as m, types\n"
            "_real = m.distribution\n"
            f"m.distribution = lambda name: (types.SimpleNamespace(read_text=lambda f: {record!r}) "
            "if name == 'emcpy' else _real(name))")


def test_tested_commit_matches_requirements():
    pinned = re.search(r"emcpy\.git@([0-9a-f]{40})", (ROOT / "requirements.txt").read_text())
    assert pinned and pinned.group(1) == EMCPY_COMMIT


def test_installed_commit_from_pip():
    record = json.dumps({"vcs_info": {"commit_id": "abc123"}})
    with patch("importlib.metadata.distribution", return_value=types.SimpleNamespace(read_text=lambda f: record)):
        assert figures._installed_emcpy_commit() == "abc123"
    with patch("importlib.metadata.distribution", return_value=types.SimpleNamespace(read_text=lambda f: None)):
        assert figures._installed_emcpy_commit() is None                     # not installed from git


def test_other_commit_warns_tested_commit_is_quiet():
    other = _import_figures(_pip_recorded("3f2a91c" + "0" * 33))
    assert other.returncode == 0 and "EMCPy is at commit 3f2a91c" in other.stderr
    assert f"@{EMCPY_COMMIT}" in other.stderr
    same = _import_figures(_pip_recorded(EMCPY_COMMIT))
    assert same.returncode == 0 and "EMCPy is at commit" not in same.stderr


def test_old_emcpy_gets_install_instructions(tmp_path):
    """An EMCPy without HeatMap (like pre-V2 releases) says how to fix it, not 'pip install emcpy'."""
    pkg = tmp_path / "emcpy" / "plots"
    pkg.mkdir(parents=True)
    (tmp_path / "emcpy" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    (pkg / "plots.py").write_text("class BarPlot: pass\nclass HorizontalLine: pass\nclass LinePlot: pass\n")
    run = _import_figures(extra_path=tmp_path)
    assert run.returncode != 0
    assert "cannot import name 'HeatMap'" in run.stderr and "not on PyPI" in run.stderr
    assert f"emcpy.git@{EMCPY_COMMIT}" in run.stderr
