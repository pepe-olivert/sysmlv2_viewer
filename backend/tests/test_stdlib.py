"""SysML v2 standard library loading and library-aware name resolution.

Uses the official library of the pinned toolchain release (2026-08), installed by toolchain/install.py (in the
backend image at build time); library-dependent tests are skipped with an explanation when it is not installed.
"""

import shutil

import pytest

from backend_support import index, parser_release, rels, requires_library
from sysml_ir.config import load_config
from sysml_ir.pipeline import build_ir
from sysml_ir.stdlib import ENV_SEED_INDEX, load_manifest, load_standard_library

REAL_FILE = "Kernel Libraries/Kernel Data Type Library/ScalarValues.kerml"
BASE_FILE = "Kernel Libraries/Kernel Semantic Library/Base.kerml"


def model(adapter, tmp_path, text, **cfg):
    (tmp_path / "model").mkdir(exist_ok=True)
    (tmp_path / "model" / "m.sysml").write_text(text, encoding="utf-8")
    return build_ir(load_config(model_dir=str(tmp_path / "model"), **cfg), adapter)


def typing(ir, source):
    return rels(ir, "FeatureTyping", source=source)[0]


def small_library(tmp_path, files=(REAL_FILE, BASE_FILE)):
    """A partial copy of the installed official library (for version/integrity tests)."""
    src = load_config().standard_library.path
    dest = tmp_path / "lib" / "sysml.library"
    for rel in files:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src / rel, dest / rel)
    return dest


def test_manifest_pins_the_validator_compatible_release():
    m = load_manifest("2024-04")
    assert m["commit"] == "09d2a8f1747ef5d6f5716d184b79544d19190cdf"
    assert m["repository"] == "https://github.com/Systems-Modeling/SysML-v2-Release"
    assert REAL_FILE in m["files"] and len(m["files"]) == 93


def manifest_files() -> int:
    return len(load_manifest(load_config().standard_library.release)["files"])


def test_every_registered_release_has_its_manifest():
    assert len(load_manifest("2024-04")["files"]) == 93 and len(load_manifest("2026-08")["files"]) == 94
    assert load_manifest("2026-08")["commit"] == "fb97b754f29588b8e9c7a35f370880cd15eb29e7"


@requires_library
def test_official_library_loads_verified_and_without_parse_errors(adapter):
    lib = load_standard_library(load_config().standard_library, adapter)
    assert lib.info["status"] == "loaded"
    assert lib.info["files"] == lib.info["verifiedFiles"] == manifest_files()
    assert lib.info["parseErrors"] == 0
    assert {"ScalarValues", "Base", "Parts", "ISQ", "SI"} <= set(lib.info["packages"])
    real = next(e for e in lib.elements if e.name == "Real" and e.owner is not None and e.owner.name == "ScalarValues")
    assert real.kind == "DataType" and real.origin == "library"
    assert [r.target_ref.text for r in real.relationships if r.type == "Subclassification"] == ["Complex"]
    again = load_standard_library(load_config().standard_library, adapter)
    assert again.info["cacheHits"] == manifest_files()  # extraction cached by content hash


@requires_library
def test_qualified_reference_needs_no_import(adapter, tmp_path):
    ir = model(adapter, tmp_path, "package P { attribute def A { attribute x : ScalarValues::Real; } }")
    t = typing(ir, "P::A::x")
    assert (t["status"], t["target"]) == ("resolved", "ScalarValues::Real")
    lib = {e["id"]: e for e in ir["libraryElements"]}
    assert lib["ScalarValues::Real"]["location"]["file"] == "sysml.library/" + REAL_FILE
    # the specialization chain is resolved inside the library (through ScalarValues' private import of Base)
    assert lib["ScalarValues::ScalarValue"]["generals"] == ["Base::DataValue"]
    assert lib["Base::DataValue"]["generals"] == ["Base::Anything"]


@requires_library
@pytest.mark.parametrize("imp", ["private import ScalarValues::Real;", "private import ScalarValues::*;",
                                 "public import ScalarValues::*;", "import ScalarValues::*;"])
def test_unqualified_reference_through_import(adapter, tmp_path, imp):
    ir = model(adapter, tmp_path, f"package P {{ {imp} attribute def A {{ attribute x : Real; }} }}")
    if not imp.startswith(("private", "public")) and parser_release(adapter) != "2024-04.1":
        # 2026-08 made the import visibility mandatory (KerML.xtext ImportPrefix); the official Pilot 0.62.0
        # rejects this input as well, so the viewer reports a syntax error instead of resolving through it
        assert [d["code"] for d in ir["diagnostics"]].count("PARSE_ERROR") >= 1
        assert typing(ir, "P::A::x")["target"] is None
        return
    assert typing(ir, "P::A::x")["target"] == "ScalarValues::Real"
    assert not [d for d in ir["diagnostics"] if d["severity"] != "info"]


@requires_library
def test_missing_import_is_reported_and_not_resolved(adapter, tmp_path):
    ir = model(adapter, tmp_path, "package P { attribute def A { attribute x : Real; } }")
    t = typing(ir, "P::A::x")
    assert t["status"] == "missing-import" and t["target"] is None
    assert t["candidates"] == ["ScalarValues::Real"]
    assert [d["code"] for d in ir["diagnostics"]] == ["MISSING_IMPORT"]


@requires_library
def test_private_import_is_not_re_exported(adapter, tmp_path):
    ir = model(adapter, tmp_path,
               "package A { private import ScalarValues::Real; attribute a : Real; }\n"
               "package B { private import A::*; attribute b : Real; }")
    assert typing(ir, "A::a")["target"] == "ScalarValues::Real"
    assert typing(ir, "B::b")["status"] == "missing-import"


@requires_library
def test_ambiguous_names_across_model_and_library(adapter, tmp_path):
    ir = model(adapter, tmp_path,
               "package Units { attribute def Real; }\n"
               "package P { private import ScalarValues::*; private import Units::*; attribute x : Real; }\n"
               "package Q { private import Units::*; attribute y : Real; }")
    t = typing(ir, "P::x")
    assert t["status"] == "ambiguous" and t["target"] is None
    assert t["candidates"] == ["ScalarValues::Real", "Units::Real"]
    assert typing(ir, "Q::y")["target"] == "Units::Real"
    # owned names shadow imported library names (no ambiguity inside the declaring package)
    ir2 = model(adapter, tmp_path, "package R { private import ScalarValues::*; attribute def Real; attribute z : Real; }")
    assert typing(ir2, "R::z")["target"] == "R::Real"


def test_missing_library_installation_is_reported(adapter, tmp_path):
    ir = model(adapter, tmp_path, "package P { private import ScalarValues::Real; attribute x : Real; }",
               library_path=str(tmp_path / "not-installed"))
    assert ir["libraries"][0]["status"] == "missing"
    codes = [d["code"] for d in ir["diagnostics"]]
    assert "STANDARD_LIBRARY_NOT_FOUND" in codes
    imp = rels(ir, "Import", source="P")[0]
    assert imp["status"] == "unresolved" and "standard library is not loaded" in imp["message"]
    assert typing(ir, "P::x")["status"] == "unresolved"


def test_library_can_be_disabled_explicitly(adapter, tmp_path):
    ir = model(adapter, tmp_path, "package P { attribute x : ScalarValues::Real; }", no_library=True)
    assert ir["libraries"][0]["status"] == "disabled"
    assert "STANDARD_LIBRARY_DISABLED" in [d["code"] for d in ir["diagnostics"]]
    assert typing(ir, "P::x")["status"] == "unresolved"


@requires_library
def test_incomplete_or_modified_library_is_detected(adapter, tmp_path):
    lib = small_library(tmp_path)
    with (lib / REAL_FILE).open("a", encoding="utf-8") as fh:
        fh.write("\n// locally modified\n")
    ir = model(adapter, tmp_path, "package P { private import ScalarValues::Real; attribute x : Real; }",
               library_path=str(lib))
    info = ir["libraries"][0]
    assert info["status"] == "loaded-modified" and info["files"] == 2
    msg = next(d["message"] for d in ir["diagnostics"] if d["code"] == "STANDARD_LIBRARY_MODIFIED")
    assert "1 modified" in msg and f"{manifest_files() - 2} missing" in msg
    assert typing(ir, "P::x")["target"] == "ScalarValues::Real"  # still usable, but flagged


@requires_library
def test_unknown_release_is_unverified(adapter, tmp_path, monkeypatch):
    lib = small_library(tmp_path)
    cfg = load_config(model_dir=str(tmp_path), library_path=str(lib))
    cfg.standard_library.release = "1999-01"
    loaded = load_standard_library(cfg.standard_library, adapter)
    assert loaded.info["status"] == "loaded-unverified"
    assert [d.code for d in loaded.diagnostics] == ["STANDARD_LIBRARY_UNVERIFIED"]


@requires_library
def test_library_cache_entries_are_written_whole(adapter, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_SEED_INDEX, raising=False)  # parse, not read from the image's prebuilt index
    cfg = load_config(model_dir=str(tmp_path), library_path=str(small_library(tmp_path)))
    cfg.standard_library.cache_dir = tmp_path / "cache"
    assert load_standard_library(cfg.standard_library, adapter).info["cacheHits"] == 0
    written = sorted(p.name for p in (tmp_path / "cache").iterdir())
    assert len(written) == 2 and all(n.endswith(".pickle") for n in written)  # no temporary file left behind
    assert load_standard_library(cfg.standard_library, adapter).info["cacheHits"] == 2


@requires_library
def test_failed_library_cache_write_keeps_the_extraction(adapter, tmp_path, monkeypatch):
    import sysml_ir.stdlib as stdlib

    def no_space(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.delenv(ENV_SEED_INDEX, raising=False)
    monkeypatch.setattr(stdlib.pickle, "dump", no_space)
    cfg = load_config(model_dir=str(tmp_path), library_path=str(small_library(tmp_path)))
    cfg.standard_library.cache_dir = tmp_path / "cache"
    loaded = load_standard_library(cfg.standard_library, adapter)
    assert loaded.info["files"] == 2 and loaded.info["parseErrors"] == 0
    assert any(e.name == "Real" for e in loaded.elements)
    assert list((tmp_path / "cache").iterdir()) == []  # neither a partial entry nor a temporary file


@requires_library
def test_incompatible_library_syntax_is_reported(adapter, tmp_path):
    lib = small_library(tmp_path)
    (lib / REAL_FILE).write_text("standard library package ScalarValues { datatype Real specializes ; }",
                                 encoding="utf-8")
    ir = model(adapter, tmp_path, "package P { private import ScalarValues::Real; attribute x : Real; }",
               library_path=str(lib))
    assert ir["libraries"][0]["parseErrors"] >= 1
    assert "STANDARD_LIBRARY_PARSE_ERROR" in [d["code"] for d in ir["diagnostics"]]


@requires_library
def test_library_elements_stay_out_of_the_model(example_ir):
    assert all(not e["location"]["file"].startswith("sysml.library/") for e in example_ir["elements"])
    assert len(example_ir["libraryElements"]) < 20  # only what the model references (+ owners, generals)
    assert example_ir["summary"]["library"]["elements"] > 10000
    lib_ids = {e["id"] for e in example_ir["libraryElements"]}
    to_lib = [r for r in example_ir["relationships"] if r["status"] == "resolved" and r["target"] in lib_ids]
    assert example_ir["summary"]["relationshipsToLibrary"] == len(to_lib)
    # counted in the example's source text: per file, attribute typings by ScalarValues::Real / ::String and the
    # 'private import ScalarValues::...' memberships
    by_file = {}
    for r in to_lib:
        by_file.setdefault(r["location"]["file"], []).append((r["type"], r["target"]))
    assert sorted(by_file["01_Types.sysml"]) == sorted(
        [("FeatureTyping", "ScalarValues::Real")] * 3 + [("FeatureTyping", "ScalarValues::String")]
        + [("Import", "ScalarValues::Real"), ("Import", "ScalarValues::String")])
    assert sorted(by_file["03_Structure.sysml"]) == sorted(
        [("FeatureTyping", "ScalarValues::Real")] * 5 + [("FeatureTyping", "ScalarValues::String")]
        + [("Import", "ScalarValues::Real"), ("Import", "ScalarValues::String")])
    assert example_ir["summary"]["relationshipsResolved"] == example_ir["summary"]["relationships"]
