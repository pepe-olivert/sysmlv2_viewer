"""Constants and markers of the parser-generator tests.

A module name of its own, not 'conftest': the backend, validation and parser-generator suites can then
run in one pytest session."""

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
GENERATOR = Path(__file__).resolve().parents[1]
REPO = GENERATOR.parents[1]
sys.path.insert(0, str(GENERATOR))

DATA = Path(__file__).resolve().parent / "data"
RELEASE = "2026-08"  # the release line installed by toolchain/install.py (toolchain/release.json)
RELEASES = ("2024-04.1", RELEASE)  # every release definition in parser/generator/releases/


def _work() -> Path:
    """Directory with pinned inputs: sources/<release>/ and antlr/<jar> (kept by toolchain/install.py; the backend
    image also fetches the 2024-04.1 sources for these tests)."""
    explicit = os.environ.get("GRAMMARGEN_WORK")
    return Path(explicit) if explicit else REPO / ".cache" / "toolchain" / "generator-inputs"


WORK = _work()
JAR = WORK / "antlr" / "antlr4-4.13.2-complete.jar"


def sources(release: str) -> Path:
    return WORK / "sources" / release


requires_inputs = pytest.mark.skipif(
    not (JAR.is_file() and all(sources(r).is_dir() for r in RELEASES) and shutil.which("java")),
    reason=f"pinned grammar sources / ANTLR jar / java not available in {WORK} (run the tests in the backend image)")
