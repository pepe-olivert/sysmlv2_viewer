import pytest

from backend_support import FIXTURES, MODEL_DIR, load_config  # noqa: F401  (also puts backend/ on sys.path)
from sysml_ir.pipeline import build_ir
from sysml_ir.validator_adapter import SysMLv2ParserAdapter


@pytest.fixture(scope="session")
def adapter():
    # the parser of the pinned toolchain release, exactly as the viewer configuration resolves it
    return SysMLv2ParserAdapter(load_config().validator_path)


@pytest.fixture(scope="session")
def example_ir(adapter):
    """The bundled example model, loaded with the viewer configuration (independent of the user's sysml/)."""
    return build_ir(load_config(model_dir=str(MODEL_DIR)), adapter)


@pytest.fixture(scope="session")
def multi_ir(adapter):
    return build_ir(load_config(model_dir=str(FIXTURES / "multi")), adapter)
