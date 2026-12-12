"""End-to-end tests running the real Pilot Implementation and the real generated ANTLR parser.

Each control states which layer must reject it: the ANTLR parser checks syntax only, the Pilot checks syntax, name
resolution (all files together, with the standard library) and its implemented semantic constraints.
"""

import json
import shutil

import pytest

from validation_support import DATA, EXAMPLE_MODEL, requires_antlr, requires_pilot
from sysmlval import antlr as antlrmod
from sysmlval import env as envmod
from sysmlval import pilot as pilotmod

pytestmark = [requires_pilot, requires_antlr]
tc = envmod.toolchain


def both(files):
    return antlrmod.run_antlr(files), pilotmod.run_pilot(files)


def test_example_model_is_officially_valid():
    files = sorted(EXAMPLE_MODEL.glob("*.sysml"))
    assert len(files) == 6
    a, p = both(files)
    assert a["status"] == antlrmod.ACCEPT
    assert p["status"] == pilotmod.VALID, p["reason"]
    assert all(ph["completed"] for ph in p["phases"])
    assert {c["name"]: c["passed"] for c in p["canaries"]} == {"semantic": True, "linking": True}
    assert p["counts"]["errors"] == 0 and p["counts"]["warnings"] == 0


def test_valid_control():
    a, p = both([DATA / "valid.sysml"])
    assert (a["status"], p["status"]) == (antlrmod.ACCEPT, pilotmod.VALID)


def test_syntax_error_is_rejected_by_both_engines():
    a, p = both([DATA / "syntax_invalid.sysml"])
    assert a["status"] == antlrmod.REJECT and a["files"][0]["errors"][0]["line"] == 5
    assert p["status"] == pilotmod.INVALID and p["counts"]["errorsByCategory"]["SYNTAX"] >= 1


def test_semantic_error_is_found_only_by_the_pilot():
    a, p = both([DATA / "semantic_invalid.sysml"])
    assert a["status"] == antlrmod.ACCEPT  # syntactically valid: a parse is not semantic validity
    assert p["status"] == pilotmod.INVALID
    assert p["counts"]["errorsByCategory"] == {"SYNTAX": 0, "NAME_RESOLUTION": 0, "SEMANTIC": 2}
    assert p["counts"]["semanticConstraints"] == {"validatePortUsageType": 1, "validateOccurrenceUsageType": 1}
    lines = sorted(i["line"] for f in p["files"] for i in f["issues"] if i["severity"] == "ERROR")
    assert lines == [11, 12]


def test_unresolved_reference_is_a_name_resolution_error():
    a, p = both([DATA / "unresolved.sysml"])
    assert a["status"] == antlrmod.ACCEPT
    assert p["status"] == pilotmod.INVALID and p["counts"]["errorsByCategory"]["NAME_RESOLUTION"] >= 1
    issue = next(i for f in p["files"] for i in f["issues"] if i["category"] == "NAME_RESOLUTION")
    assert issue["line"] == 4 and "Pump" in issue["message"]


def test_cross_file_references_resolve_when_files_are_validated_together():
    files = sorted((DATA / "cross_file").glob("*.sysml"))
    a, p = both(files)
    assert (a["status"], p["status"]) == (antlrmod.ACCEPT, pilotmod.VALID), p["reason"]
    # the same file without the file that defines its types: name resolution fails (a missing dependency)
    a, p = both([DATA / "cross_file" / "b_assembly.sysml"])
    assert a["status"] == antlrmod.ACCEPT
    assert p["status"] == pilotmod.INVALID and p["counts"]["errorsByCategory"]["NAME_RESOLUTION"] >= 1


def test_result_does_not_depend_on_input_file_order():
    # a_behavior.sysml sends via a port that b_structure.sysml declares in a part def; the nested state def has
    # no featuring context for it (validateConnectorTypeFeaturing). The violation is only visible once
    # b_structure.sysml is transformed, so a runner that transforms each file just before validating it reports
    # the model VALID when a_behavior.sysml comes first and INVALID otherwise.
    files = sorted((DATA / "order_dependence").glob("*.sysml"))
    results = [pilotmod.run_pilot(order) for order in (files, files[::-1])]
    for p in results:
        assert p["status"] == pilotmod.INVALID, p["reason"]
        assert p["counts"]["semanticConstraints"] == {"validateConnectorTypeFeaturing": 1}
    issues = [sorted((f["path"], i["line"], i["code"]) for f in p["files"] for i in f["issues"]) for p in results]
    assert issues[0] == issues[1]


def test_paths_are_reported_relative_to_the_given_root():
    p = pilotmod.run_pilot(sorted((DATA / "cross_file").glob("*.sysml")), root=DATA / "cross_file")
    assert [f["path"] for f in p["files"]] == ["a_definitions.sysml", "b_assembly.sysml"]


def test_timeout_is_validation_not_completed():
    r = pilotmod.run_pilot([DATA / "valid.sysml"], timeout=0.5)
    assert r["status"] == pilotmod.NOT_COMPLETED and r["reason"].startswith("TIMEOUT")
    assert pilotmod.EXIT_CODES[r["status"]] == 2


def test_missing_standard_library_is_a_tool_error(monkeypatch, tmp_path):
    """Infrastructure failure: a Pilot installation without its standard library never yields a result."""
    real = envmod.pilot_paths()
    home = tmp_path / "pilot" / envmod.load_lock()["pilot"]["version"]
    home.mkdir(parents=True)
    (home / real["jar"].name).symlink_to(real["jar"])
    (home / "runner-classes").symlink_to(real["classes"], target_is_directory=True)
    shutil.copy(real["installed"], home / "INSTALLED.json")
    monkeypatch.setenv(envmod.PILOT_HOME_ENV, str(tmp_path / "pilot"))
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("LIBRARY_INVALID")


def test_installed_parser_belongs_to_the_pinned_release():
    root = envmod.locate_validator()
    info = envmod.validator_info(root)
    expected = tc.definition()["parser"]
    assert info["provider"] == expected["provider"] and info["parserTreeModified"] is False
    assert info["artifactTreeSha256"] == expected["artifactTreeSha256"] and info["commit"] is None
    assert tc.verify_parser(root) == []
    res = antlrmod.run_antlr(sorted(EXAMPLE_MODEL.glob("*.sysml")))
    assert res["status"] == antlrmod.ACCEPT and "not an OMG or Pilot validator" in res["scope"]


def test_corrupt_parser_artifact_is_refused(monkeypatch, tmp_path):
    real = envmod.locate_validator()
    root = tmp_path / "copy" / real.name
    shutil.copytree(real, root)
    target = next(root.rglob("SysMLv2Parser.py"))
    target.write_text(target.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
    monkeypatch.setenv(envmod.VALIDATOR_ENV, str(root))
    res = antlrmod.run_antlr([DATA / "valid.sysml"])
    assert res["status"] == antlrmod.TOOL_ERROR and "artifacts modified" in res["reason"]
    assert tc.verify_parser(root)  # also rejected by the installation verifier
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and "TOOLCHAIN_MISMATCH" in r["reason"]


def test_incompatible_antlr_runtime_is_refused(monkeypatch):
    monkeypatch.setattr(tc, "antlr_runtime_version", lambda: "4.9.3")
    res = antlrmod.run_antlr([DATA / "valid.sysml"])
    assert res["status"] == antlrmod.TOOL_ERROR and "antlr4-python3-runtime 4.9.3" in res["reason"]


# Import visibility: 2026-08 KerML.xtext makes the visibility of an import mandatory; both the official Pilot and
# the generated parser reject an import without it.
IMPORT_FORMS = {
    "private": "package P { private import ScalarValues::*; attribute def A { attribute x : Real; } }\n",
    "public": "package P { public import ScalarValues::*; attribute def A { attribute x : Real; } }\n",
    "implicit": "package P { import ScalarValues::*; attribute def A { attribute x : Real; } }\n",
}


@pytest.mark.parametrize("form", sorted(IMPORT_FORMS))
def test_import_visibility_of_the_pinned_release(form, tmp_path):
    src = tmp_path / f"import_{form}.sysml"
    src.write_text(IMPORT_FORMS[form], encoding="utf-8")
    a, p = both([src])
    if form != "implicit":
        assert (a["status"], p["status"]) == (antlrmod.ACCEPT, pilotmod.VALID)
    else:
        assert (a["status"], p["status"]) == (antlrmod.REJECT, pilotmod.INVALID)
        assert p["counts"]["errorsByCategory"]["SYNTAX"] >= 1
        assert a["files"][0]["errors"][0]["line"] == 1


def test_cli_exit_codes(tmp_path):
    import subprocess
    import sys
    cli = envmod.VALIDATION_DIR / "validate.py"
    run = lambda *args: subprocess.run([sys.executable, "-B", str(cli), *map(str, args)], capture_output=True, text=True)  # noqa: E731
    assert run("pilot", DATA / "valid.sysml", "--json", tmp_path / "v.json").returncode == 0
    assert json.loads((tmp_path / "v.json").read_text(encoding="utf-8"))["status"] == pilotmod.VALID
    assert run("pilot", DATA / "semantic_invalid.sysml", "--json", tmp_path / "s.json").returncode == 1
    assert run("antlr", DATA / "syntax_invalid.sysml", "--json", tmp_path / "a.json").returncode == 1
    assert run("antlr", DATA / "valid.sysml", "--json", tmp_path / "b.json").returncode == 0
