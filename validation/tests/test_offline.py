"""Tests that need neither Java nor the ANTLR parser: classification and every infrastructure failure path."""

import json

from validation_support import DATA
from sysmlval import antlr as antlrmod
from sysmlval import env as envmod
from sysmlval import pilot as pilotmod

tc = envmod.toolchain


def test_issue_categories():
    assert pilotmod.categorize({"code": pilotmod.SYNTAX_CODE, "syntaxError": True}) == "SYNTAX"
    assert pilotmod.categorize({"code": pilotmod.LINKING_CODE}) == "NAME_RESOLUTION"
    issue = {"code": "validatePartUsageType_"}
    assert pilotmod.categorize(issue) == "SEMANTIC"
    assert pilotmod.constraint_name(issue) == "validatePartUsageType"


def test_missing_java_is_tool_error(monkeypatch, tmp_path):
    monkeypatch.setattr(envmod, "find_java", lambda: None)
    r = pilotmod.run_pilot([tmp_path / "x.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("JAVA_NOT_FOUND")


def test_not_installed_is_tool_error(monkeypatch, tmp_path):
    monkeypatch.setenv(envmod.PILOT_HOME_ENV, str(tmp_path))
    monkeypatch.setattr(envmod, "find_java", lambda: "/usr/bin/java")
    r = pilotmod.run_pilot([tmp_path / "x.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("PILOT_NOT_INSTALLED")
    assert pilotmod.EXIT_CODES[r["status"]] == 3


def test_missing_validator_is_tool_error(monkeypatch, tmp_path):
    monkeypatch.setattr(envmod, "locate_validator", lambda explicit=None: None)
    r = antlrmod.run_antlr([tmp_path / "x.sysml"])
    assert r["status"] == antlrmod.TOOL_ERROR and r["reason"].startswith("VALIDATOR_NOT_FOUND")


def test_committed_code_has_no_machine_specific_paths():
    code = (list(envmod.VALIDATION_DIR.rglob("*.py")) + list((envmod.REPO_ROOT / "toolchain").rglob("*.py"))
            + list((envmod.REPO_ROOT / "toolchain").rglob("*.json")) + [envmod.runner_source()])
    for p in code:
        if "tests" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        assert "C:\\Users" not in text and "/mnt/c/" not in text and "/home/" not in text, p


def test_scope_text_names_the_pinned_release():
    lock = envmod.load_lock()
    assert pilotmod.scope_for(lock).startswith(f"Official SysML v2 Pilot Implementation {lock['pilot']['version']} "
                                               f"(tag {lock['pilot']['tag']})")
    assert "not universal correctness" in pilotmod.scope_for(lock)


def _fake_installation(monkeypatch, tmp_path, phases, canaries, files=()):
    lock = envmod.load_lock()
    dist = lock["pilot"]["distribution"]
    paths = {"home": tmp_path, "jar": tmp_path / "pilot.jar", "library": tmp_path / "lib", "classes": tmp_path / "c",
             "installed": tmp_path / "INSTALLED.json"}
    paths["jar"].write_bytes(b"jar")
    paths["installed"].write_text(json.dumps({"distributionSha256": dist["sha256"],
                                              "jarSha256": envmod.sha256_file(paths["jar"])}), encoding="utf-8")
    monkeypatch.setitem(dist, "jarSha256", envmod.sha256_file(paths["jar"]))
    monkeypatch.setattr(envmod, "load_lock", lambda: lock)
    monkeypatch.setattr(envmod, "pilot_paths", lambda lock=None: paths)
    monkeypatch.setattr(envmod, "find_java", lambda: "java")
    monkeypatch.setattr(envmod, "verify_library", lambda lib, lock=None: {"ok": True})
    monkeypatch.setattr(envmod, "toolchain_check", lambda root=None: {"consistent": True, "problems": []})
    monkeypatch.setattr(pilotmod, "ensure_runner_current", lambda log=None: None)

    def fake_run(cmd, **kw):
        out = cmd[cmd.index("--out") + 1]
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"phases": [{"name": n, "completed": ok} for n, ok in phases],
                       "files": list(files), "canaries": canaries}, fh)
        import subprocess
        return subprocess.CompletedProcess(cmd, 2, "", "")
    monkeypatch.setattr(pilotmod.subprocess, "run", fake_run)
    return paths


def test_failed_canary_is_never_valid(monkeypatch, tmp_path):
    """A run whose canary did not fire proves nothing about the checks: VALIDATION_NOT_COMPLETED, not VALID."""
    phases = [(n, n != "canary") for n in ("arguments", "setup", "library", "load-inputs", "transform-inputs", "validate", "canary")]
    _fake_installation(monkeypatch, tmp_path, phases, [{"name": "semantic", "passed": False, "issues": []}])
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.NOT_COMPLETED and r["reason"].startswith("PHASE_FAILED:canary")


def test_library_phase_failure_is_a_tool_error(monkeypatch, tmp_path):
    phases = [(n, n != "library") for n in ("arguments", "setup", "library")]
    _fake_installation(monkeypatch, tmp_path, phases, [])
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("PHASE_FAILED:library")


def test_runner_without_output_is_a_tool_error(monkeypatch, tmp_path):
    _fake_installation(monkeypatch, tmp_path, [], [])
    import subprocess
    monkeypatch.setattr(pilotmod.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "boom"))
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("RUNNER_CRASHED")


def test_modified_jar_is_a_tool_error(monkeypatch, tmp_path):
    paths = _fake_installation(monkeypatch, tmp_path, [], [])
    paths["jar"].write_bytes(b"tampered")
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("PILOT_JAR_MODIFIED")


def test_invalid_library_is_a_tool_error(monkeypatch, tmp_path):
    _fake_installation(monkeypatch, tmp_path, [], [])
    monkeypatch.setattr(envmod, "verify_library", lambda lib, lock=None: {"ok": False})
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("LIBRARY_INVALID")


def test_missing_input_is_a_tool_error(monkeypatch, tmp_path):
    _fake_installation(monkeypatch, tmp_path, [], [])
    r = pilotmod.run_pilot([tmp_path / "missing.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and r["reason"].startswith("INPUT_NOT_FOUND")


def test_errors_make_a_completed_run_invalid(monkeypatch, tmp_path):
    phases = [(n, True) for n in ("arguments", "setup", "library", "load-inputs", "transform-inputs", "validate", "canary")]
    files = [{"path": "x.sysml", "issues": [{"severity": "ERROR", "code": "validatePortUsageType_", "line": 3}]}]
    _fake_installation(monkeypatch, tmp_path, phases, [{"name": "semantic", "passed": True, "issues": []}], files)
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.INVALID and r["counts"]["errorsByCategory"]["SEMANTIC"] == 1


# -- the toolchain in use must be the pinned release line ---------------------------------------------------------------

def test_definitions_are_coherent():
    assert tc.check_definitions() == []
    assert envmod.lock_file() == tc.pilot_lock_path()
    assert envmod.load_lock()["pilot"]["version"] == tc.definition()["releaseLine"]["pilotVersion"]


def test_wrong_pilot_installation_is_detected():
    lock = envmod.load_lock()
    dist = lock["pilot"]["distribution"]
    assert pilotmod.installation_mismatch(lock, {"distributionSha256": dist["sha256"], "jarSha256": dist.get("jarSha256")}) is None
    assert "PILOT_INSTALLATION_MISMATCH" in pilotmod.installation_mismatch(lock, {"distributionSha256": "0" * 64})


def test_image_built_for_another_release_is_refused(monkeypatch, tmp_path):
    rec = tmp_path / "installed.json"
    rec.write_text(json.dumps({"release": "1999-01", "parserRoot": str(tmp_path / "none")}), encoding="utf-8")
    monkeypatch.setenv(tc.INSTALLED_ENV, str(rec))
    check = envmod.toolchain_check(None)
    assert not check["consistent"] and "built for toolchain 1999-01" in check["problems"][0]


def test_pilot_lock_of_another_release_line_is_refused(monkeypatch, tmp_path):
    lock = json.loads(tc.pilot_lock_path().read_text(encoding="utf-8"))
    lock["pilot"]["version"], lock["pilot"]["tag"] = "0.41.1", "2024-04.1"
    other = tmp_path / "pilot.lock.json"
    other.write_text(json.dumps(lock), encoding="utf-8")
    monkeypatch.setattr(tc, "pilot_lock_path", lambda: other)
    d = tc.definition()
    monkeypatch.setattr(tc, "definition", lambda: dict(d, pilotLock=str(other)))
    check = tc.check()
    assert not check["consistent"] and "does not belong to release line" in check["problems"][0]
    r = pilotmod.run_pilot([DATA / "valid.sysml"])
    assert r["status"] == pilotmod.TOOL_ERROR and "TOOLCHAIN_MISMATCH" in r["reason"]
