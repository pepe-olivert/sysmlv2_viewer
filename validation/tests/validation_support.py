"""Constants and markers of the validation tests.

A module name of its own, not 'conftest': the backend, validation and parser-generator suites can then
run in one pytest session."""

import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
VALIDATION_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VALIDATION_DIR))

from sysmlval import env as envmod  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
EXAMPLE_MODEL = envmod.REPO_ROOT / "examples" / "weather-station"


def _pilot_ready() -> bool:
    paths = envmod.pilot_paths()
    return paths["installed"].is_file() and envmod.find_java() is not None


requires_pilot = pytest.mark.skipif(not _pilot_ready(), reason="Pilot not installed (toolchain/install.py) or no java")
requires_antlr = pytest.mark.skipif(envmod.locate_validator() is None, reason="ANTLR parser not installed")
