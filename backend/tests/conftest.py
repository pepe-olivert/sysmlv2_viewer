import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
MODEL_DIR = REPO_ROOT / "examples" / "weather-station"  # the bundled example (sysml/ starts as a copy of it)
FIXTURES = Path(__file__).resolve().parent / "fixtures"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sysml_ir.config import load_config  # noqa: E402
from sysml_ir.pipeline import build_ir  # noqa: E402
from sysml_ir.validator_adapter import SysMLv2ParserAdapter  # noqa: E402


def _library_installed() -> bool:
    lib = load_config().standard_library
    return lib is not None and lib.path is not None and (lib.path / "Kernel Libraries").is_dir()


LIBRARY_INSTALLED = _library_installed()
requires_library = pytest.mark.skipif(
    not LIBRARY_INSTALLED,
    reason="SysML v2 standard library not installed: run python toolchain/install.py (or the tests in the backend image)")


@pytest.fixture(scope="session")
def adapter():
    # the parser of the pinned toolchain release, exactly as the viewer configuration resolves it
    return SysMLv2ParserAdapter(load_config().validator_path)


def parser_release(adapter) -> str:
    """Grammar release of the parser in use (named by its provider manifest)."""
    return adapter.manifest["release"]


def kind(adapter, kind_2024: str) -> str:
    """An element kind as named by the metamodel of the parser's release (KIND_EQUIVALENTS renames)."""
    from sysml_ir.extractor import KIND_EQUIVALENTS

    return kind_2024 if parser_release(adapter) == "2024-04.1" else KIND_EQUIVALENTS.get(kind_2024, kind_2024)


def library_release() -> str:
    lib = load_config().standard_library
    return lib.release if lib else None


@pytest.fixture(scope="session")
def example_ir(adapter):
    """The bundled example model, loaded with the viewer configuration (independent of the user's sysml/)."""
    return build_ir(load_config(model_dir=str(MODEL_DIR)), adapter)


@pytest.fixture(scope="session")
def multi_ir(adapter):
    return build_ir(load_config(model_dir=str(FIXTURES / "multi")), adapter)


def index(ir):
    return {e["id"]: e for e in ir["elements"]}


def rels(ir, rtype=None, **match):
    out = []
    for r in ir["relationships"]:
        if rtype and r["type"] != rtype:
            continue
        if all(r.get(k) == v for k, v in match.items()):
            out.append(r)
    return out
