"""Sanity checks for the packaging scripts.

The build scripts do real work on the developer's machine (and the macOS one
only runs there), so the suite limits itself to what can be verified from any
platform: both scripts parse as bash, and they reject unknown arguments
before touching the network or the platform checks.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = (
    REPO_ROOT / "scripts" / "build-appimage.sh",
    REPO_ROOT / "scripts" / "build-macos.sh",
)


@pytest.fixture(scope="module")
def bash():
    exe = shutil.which("bash")
    if exe is None:
        pytest.skip("bash is not available")
    return exe


def test_scripts_parse_as_bash(bash):
    for script in SCRIPTS:
        result = subprocess.run(
            [bash, "-n", str(script)], capture_output=True, text=True
        )
        assert result.returncode == 0, f"{script.name}: {result.stderr}"


def test_unknown_argument_is_rejected(bash):
    for script in SCRIPTS:
        result = subprocess.run(
            [bash, str(script), "--nonsense"], capture_output=True, text=True
        )
        assert result.returncode != 0, f"{script.name} accepted --nonsense"
        assert "unknown argument" in result.stderr