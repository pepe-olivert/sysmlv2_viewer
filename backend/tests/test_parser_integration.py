"""The generated ANTLR parser is used through its manifest (not reimplemented, never discovered implicitly)."""

import os
from pathlib import Path

import pytest

from backend_support import FIXTURES, MODEL_DIR, REPO_ROOT
from sysml_ir.config import load_config
from sysml_ir.pipeline import build_ir, discover
from sysml_ir.validator_adapter import ENV_VAR, SysMLv2ParserAdapter, ValidatorNotFoundError, locate_validator


def test_parser_is_loaded_from_the_installed_toolchain(adapter):
    # the generated parser names its modules in its manifest
    expected = adapter.manifest["interface"]["dialects"]["sysml"]["parser"].rsplit(".", 1)[0]
    assert adapter.parser_cls.__module__ == expected
    assert adapter.listener_cls.__name__ == "SysMLv2Listener"
    # The parser is generated at install time and used in place; nothing is vendored into the repository.
    assert not (REPO_ROOT / "backend" / "LoggingParsers").exists()
    assert not (REPO_ROOT / "backend" / "sysml_parser").exists()
    assert not adapter.python_root.is_relative_to(REPO_ROOT / "backend")
    info = adapter.info()
    assert info["entryRule"] == "entryRuleRootNamespace"
    assert "SysML-v2-Pilot-Implementation" in (info["grammarOrigin"] or "")
    assert info["antlrRuntime"].startswith("4.13")


def test_extractor_subclasses_generated_listener(adapter):
    from sysml_ir.extractor import build_extractor_class

    assert issubclass(build_extractor_class(adapter.listener_cls), adapter.listener_cls)


def test_valid_sysml_parses_without_errors(adapter):
    for path in discover(MODEL_DIR):
        result = adapter.parse_file(path)
        assert result.ok, f"{path.name}: {[e.message for e in result.errors]}"


def test_syntax_errors_are_reported_with_location(adapter):
    result = adapter.parse_file(FIXTURES / "errors" / "bad.sysml")
    assert not result.ok
    err = result.errors[0]
    assert (err.line, err.column) == (3, 18)
    assert "mismatched input ';'" in err.message


def test_reserved_keyword_as_name_is_a_syntax_error(adapter):
    # 'frame' is a SysML v2 keyword and cannot be used as an unquoted name.
    result = adapter.parse_text("package P { part def A { part frame : A; } }")
    assert not result.ok
    assert result.errors[0].line == 1


def test_parse_errors_flow_into_diagnostics_and_partial_extraction(adapter):
    ir = build_ir(load_config(model_dir=str(FIXTURES / "errors")), adapter)
    assert ir["summary"]["filesWithSyntaxErrors"] == 1
    assert ir["summary"]["parseErrors"] >= 1
    parse = [d for d in ir["diagnostics"] if d["code"] == "PARSE_ERROR"]
    assert parse[0]["file"] == "bad.sysml" and parse[0]["line"] == 3
    ids = {e["id"] for e in ir["elements"]}
    assert {"Bad", "Bad::A", "Bad::B"} <= ids  # error recovery keeps the rest of the file


def test_multiple_files_are_discovered_in_stable_order():
    files = [p.name for p in discover(MODEL_DIR)]
    assert files == sorted(files)
    assert len(files) == 6  # the example model 01-06


def test_missing_model_directory_is_reported(adapter, tmp_path):
    ir = build_ir(load_config(model_dir=str(tmp_path / "nope")), adapter)
    assert ir["summary"]["filesDiscovered"] == 0
    assert ir["diagnostics"][0]["code"] == "MODEL_DIR_NOT_FOUND"


def test_validator_location_errors_are_explicit(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)
    with pytest.raises(ValidatorNotFoundError):
        locate_validator(tmp_path / "missing", search_from=tmp_path)


def test_validator_path_from_environment(monkeypatch, adapter):
    monkeypatch.setenv(ENV_VAR, str(adapter.python_root))
    assert locate_validator(search_from=Path(os.sep)) == adapter.python_root


def test_explicit_parser_location_is_never_replaced(monkeypatch, tmp_path):
    # fail closed: a missing explicit parser must not silently become another parser
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "missing"))
    with pytest.raises(ValidatorNotFoundError):
        locate_validator(search_from=REPO_ROOT)


def test_sibling_parser_checkouts_are_never_discovered(monkeypatch, tmp_path, adapter):
    """Regression (standalone extraction): the third-party sibling checkout 'sysmlv2-kermlv2-validator' that the
    original adapter discovered next to an ancestor directory is no longer a parser source."""
    monkeypatch.delenv(ENV_VAR, raising=False)
    sibling = tmp_path / "sysmlv2-kermlv2-validator" / "flask-app" / "LoggingParsers" / "SysMLv2"
    sibling.mkdir(parents=True)
    (sibling / "SysMLv2Parser.py").write_text("", encoding="utf-8")
    (tmp_path / "repo" / "backend").mkdir(parents=True)
    with pytest.raises(ValidatorNotFoundError):
        locate_validator(search_from=tmp_path / "repo" / "backend")
    # a directory without the generator's manifest is not a parser, even if given explicitly
    with pytest.raises(ValidatorNotFoundError):
        locate_validator(sibling.parents[2])
