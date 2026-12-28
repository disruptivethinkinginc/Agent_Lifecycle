"""The kit's lab is the regression oracle. It must stay byte-identical and keep passing."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "lab"

PINNED = {
    "lab/engine.py": "741e5f01bf06761839629adcf5a47eb18d16fd6f50a7bd700651c3faa1dc365a",
    "lab/server.py": "aafc8a560a02e9c36e6d9c40c3d9903e3277ff337510b156ddd2a3bc313dbb75",
    "lab/smoke.py": "cf02da79d9a47c31811a451704ad956ae5697927f4cb44148dcfec902c900ea2",
    "lab/test_lab.py": "2f6602d99d0d772d14dff9da72a1ea1add44782e50598ba7b3774e900c388c3f",
    "lab/pyproject.toml": "79d365f5d539fb9d519c90237c6df6641bf4da0d0f7c5108411bb27cf8f3cc5d",
    "lab/uv.lock": "0eb0eaa65fc334c3bf6ea5649fc72e50853e86b94a5d6a383eba401708f440f2",
    "lab/destruction.py": "3140ba2f1adad83b55287e1b4067fc4ee98f3d912ed19693b1a046c5fa17bd22",
    "lab/test_destruction.py": "4d5583cebefbeadb9c21c7fd37ac06c4742c5082f9b3a3a813001a43e953558f",
    "endpoint-fixtures.mjs": "ea9026354f4dfdbc9a438ab5d528820e3b8c5ad19d9491fd6adec38a35749daa",
}


@pytest.mark.parametrize("relative", sorted(PINNED))
def test_kit_files_are_unchanged(relative):
    assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == PINNED[relative]


def test_lab_regression_suite_passes():
    proc = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=LAB, capture_output=True, text=True, timeout=120)

    assert proc.returncode == 0, proc.stderr
    assert "Ran 12 tests" in proc.stderr  # 7 retirement decisions + 5 destruction fixtures


def test_lab_still_prints_the_seven_policy_outcomes():
    proc = subprocess.run([sys.executable, "engine.py"], cwd=LAB, capture_output=True, text=True, timeout=120)

    assert [line.split()[:2] for line in proc.stdout.splitlines()] == [
        ["deleted", "BLOCKED"], ["partial", "BLOCKED"], ["waiting", "OBSERVING"],
        ["retained", "CONTAINED_WITH_RETENTION"], ["clear", "VERIFIED_IN_SCOPE"],
        ["blind", "BLOCKED"], ["returned", "REOPENED"],
    ]


def test_lab_still_prints_the_edition_and_destruction_outcomes():
    proc = subprocess.run([sys.executable, "destruction.py"], cwd=LAB, capture_output=True, text=True, timeout=120)

    assert [line.split() for line in proc.stdout.splitlines()] == [
        ["Free", "clear", "PREMIUM_REQUIRED"], ["Essentials", "clear", "PREMIUM_REQUIRED"],
        ["Professional", "clear", "PREMIUM_REQUIRED"], ["Premium", "retired", "BLOCKED"],
        ["Premium", "backup", "BLOCKED"], ["Premium", "hold", "BLOCKED"], ["Premium", "missing", "BLOCKED"],
        ["Premium", "shared", "BLOCKED"], ["Premium", "unsigned", "BLOCKED"],
        ["Premium", "clear", "SIMULATED_SCOPED_CERTIFICATE"], ["Premium", "restored", "SUPERSEDED_REOPENED"],
    ]


def test_the_four_original_lab_mcp_tools_are_preserved():
    source = (LAB / "server.py").read_text()

    for tool in ("list_cases", "review_retirement", "explain_reach", "triage_usage"):
        assert f"def {tool}(" in source
    assert source.count("@app.tool()") == 4


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_endpoint_signal_contract_passes():
    proc = subprocess.run(["node", "endpoint-fixtures.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "12 synthetic contract tests passed"
