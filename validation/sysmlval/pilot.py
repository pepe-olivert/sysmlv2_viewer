"""Run the official Pilot Implementation on a set of files and classify the outcome.

Statuses
  VALID                     every phase completed, both canaries fired, zero ERROR issues
  INVALID                   every phase completed, canaries fired, >= 1 ERROR issue in the inputs
  VALIDATION_NOT_COMPLETED  the tool ran but loading/validating an input or a canary failed, or timed out
  TOOL_ERROR                Java/jar/library missing or corrupt, runner crashed before validation
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Iterable, Optional

from . import env as envmod
from .install import ensure_runner_current

VALID = "VALID"
INVALID = "INVALID"
NOT_COMPLETED = "VALIDATION_NOT_COMPLETED"
TOOL_ERROR = "TOOL_ERROR"

EXIT_CODES = {VALID: 0, INVALID: 1, NOT_COMPLETED: 2, TOOL_ERROR: 3}

LINKING_CODE = "org.eclipse.xtext.diagnostics.Diagnostic.Linking"
SYNTAX_CODE = "org.eclipse.xtext.diagnostics.Diagnostic.Syntax"

SCOPE_TEMPLATE = (
    "Official SysML v2 Pilot Implementation {version} (tag {tag}): Xtext parsing of every input file; "
    "EMF/Xtext linking of all input files together with the {library} standard library (one ResourceSet, "
    "package-name based cross-file resolution); implicit-relationship transformation (ElementUtil.transformAll); "
    "and every @Check constraint of KerMLExpressionsValidator, KerMLValidator and SysMLValidator under "
    "CheckMode.ALL, invoked through IResourceValidator (KerMLResourceValidator). It does NOT cover constraints "
    "of the specification that this release does not implement as checks (e.g. it reports no diagnostic for an "
    "ambiguous name imported from two packages), expression evaluation, requirement satisfaction or any "
    "analysis beyond those checks. VALID means 'no errors from these checks', not universal correctness."
)
def scope_for(lock: dict) -> str:
    return SCOPE_TEMPLATE.format(version=lock["pilot"]["version"], tag=lock["pilot"]["tag"],
                                 library=lock["standardLibrary"]["release"])


def categorize(issue: dict) -> str:
    code = issue.get("code") or ""
    if issue.get("syntaxError") or code == SYNTAX_CODE:
        return "SYNTAX"
    if code.startswith(LINKING_CODE):
        return "NAME_RESOLUTION"
    return "SEMANTIC"


def constraint_name(issue: dict) -> Optional[str]:
    code = issue.get("code") or ""
    if categorize(issue) != "SEMANTIC":
        return None
    return code.rstrip("_").rsplit(".", 1)[-1] or None


def _annotate(files: list) -> None:
    for f in files:
        issues = f.get("issues") or []
        linking_lines = {i.get("line") for i in issues if categorize(i) == "NAME_RESOLUTION"}
        for i in issues:
            i["category"] = categorize(i)
            i["constraint"] = constraint_name(i)
            # a semantic error on a line that also has an unresolved reference is often a consequence of it
            i["possiblyConsequential"] = i["category"] == "SEMANTIC" and i.get("line") in linking_lines


def _counts(files: list) -> dict:
    counts = {"errors": 0, "warnings": 0, "infos": 0,
              "errorsByCategory": {"SYNTAX": 0, "NAME_RESOLUTION": 0, "SEMANTIC": 0},
              "semanticConstraints": {}}
    for f in files:
        for i in f.get("issues") or []:
            sev = i.get("severity")
            if sev == "ERROR":
                counts["errors"] += 1
                counts["errorsByCategory"][i["category"]] += 1
                if i["constraint"]:
                    counts["semanticConstraints"][i["constraint"]] = counts["semanticConstraints"].get(i["constraint"], 0) + 1
            elif sev == "WARNING":
                counts["warnings"] += 1
            else:
                counts["infos"] += 1
    return counts


def installation_mismatch(lock: dict, installed: dict) -> Optional[str]:
    """The installed Pilot must be the distribution (and, where pinned, the jar) of the selected lock."""
    dist = lock["pilot"]["distribution"]
    if installed.get("distributionSha256") != dist["sha256"] or (dist.get("jarSha256")
                                                                 and installed.get("jarSha256") != dist["jarSha256"]):
        return (f"PILOT_INSTALLATION_MISMATCH: the Pilot installed in {envmod.pilot_paths(lock)['home']} is not "
                f"{lock['pilot']['version']} as pinned by {envmod.rel(envmod.lock_file())}; rebuild the image")
    return None


def _result(status: str, reason: str, **extra) -> dict:
    try:
        scope = scope_for(envmod.load_lock())
    except (envmod.toolchain.ToolchainError, OSError, KeyError, ValueError):  # unreadable definition: still a record
        scope = "Official SysML v2 Pilot Implementation of the pinned toolchain release (definition unreadable)"
    return {"tool": "pilot", "status": status, "reason": reason, "scope": scope, **extra}


def run_pilot(files: Iterable[Path], timeout: float = 600.0, root: Optional[Path] = None) -> dict:
    """``root``: file paths in the result are reported relative to it (default: the repository root)."""
    files = [Path(f).resolve() for f in files]
    mismatch = envmod.toolchain_mismatch(envmod.toolchain_check())
    if mismatch:  # e.g. a new Pilot with an old grammar: never validate with a mixed toolchain
        return _result(TOOL_ERROR, mismatch)
    lock = envmod.load_lock()
    paths = envmod.pilot_paths(lock)

    java = envmod.find_java()
    if not java:
        return _result(TOOL_ERROR, "JAVA_NOT_FOUND: no java executable (set JAVA_HOME or SYSML_JAVA)")
    if not paths["jar"].is_file() or not paths["installed"].is_file():
        return _result(TOOL_ERROR, "PILOT_NOT_INSTALLED: run `python validation/validate.py setup` (or rebuild the image)")
    installed = json.loads(paths["installed"].read_text(encoding="utf-8"))
    if envmod.sha256_file(paths["jar"]) != installed.get("jarSha256"):
        return _result(TOOL_ERROR, "PILOT_JAR_MODIFIED: jar differs from the installed, verified jar; rebuild the image or re-run setup --force")
    problem = installation_mismatch(lock, installed)
    if problem:
        return _result(TOOL_ERROR, problem)
    lib = envmod.verify_library(paths["library"], lock)
    if not lib["ok"]:
        return _result(TOOL_ERROR, "LIBRARY_INVALID: standard library missing or not matching the pinned manifest",
                       library=lib)
    err = ensure_runner_current(log=lambda *_: None)
    if err:
        return _result(TOOL_ERROR, "RUNNER_COMPILE_FAILED: " + err)
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        return _result(TOOL_ERROR, "INPUT_NOT_FOUND: " + ", ".join(missing))

    with tempfile.TemporaryDirectory() as tmpd:
        out = Path(tmpd) / "pilot.json"
        cmd = [java, "-Xss8m", "-cp", os.pathsep.join([str(paths["jar"]), str(paths["classes"])]),
               lock["runner"]["mainClass"], "--library", str(paths["library"]),
               "--root", str(Path(root) if root else envmod.REPO_ROOT), "--out", str(out), *map(str, files)]
        started = time.monotonic()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return _result(NOT_COMPLETED, f"TIMEOUT after {timeout:.0f}s", durationSeconds=round(time.monotonic() - started, 2))
        except OSError as e:
            return _result(TOOL_ERROR, f"JAVA_EXEC_FAILED: {e}")
        duration = round(time.monotonic() - started, 2)
        stderr_tail = [ln for ln in proc.stderr.splitlines() if not ln.startswith("log4j:WARN")][-30:]
        if not out.is_file():
            return _result(TOOL_ERROR, f"RUNNER_CRASHED: exit {proc.returncode}, no result written",
                           exitCode=proc.returncode, stderrTail=stderr_tail, durationSeconds=duration)
        try:
            raw = json.loads(out.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            return _result(TOOL_ERROR, f"RUNNER_OUTPUT_UNREADABLE: {e}", exitCode=proc.returncode, stderrTail=stderr_tail)

    phases = {p["name"]: p for p in raw.get("phases", [])}
    file_results = raw.get("files", [])
    _annotate(file_results)
    for c in raw.get("canaries", []):
        _annotate([c])
    base = {
        "exitCode": proc.returncode,
        "durationSeconds": duration,
        "javaVersion": raw.get("javaVersion"),
        "runnerVersion": raw.get("runnerVersion"),
        "checkMode": raw.get("checkMode"),
        "phases": raw.get("phases", []),
        "files": file_results,
        "canaries": [{"name": c["name"], "passed": c.get("passed", False),
                      "expectedCodePrefix": c.get("expectedCodePrefix"),
                      "observed": [{"code": i.get("code"), "message": i.get("message")} for i in c.get("issues", [])]}
                     for c in raw.get("canaries", [])],
        "counts": _counts(file_results),
        "stderrTail": stderr_tail,
    }
    for name in ("arguments", "setup", "library"):
        if name in phases and not phases[name]["completed"]:
            return _result(TOOL_ERROR, f"PHASE_FAILED:{name}: {phases[name].get('error', '')[:500]}", **base)
    for name in ("setup", "library", "load-inputs", "transform-inputs", "validate", "canary"):
        if name not in phases:
            return _result(NOT_COMPLETED, f"PHASE_MISSING:{name}", **base)
        if not phases[name]["completed"]:
            return _result(NOT_COMPLETED, f"PHASE_FAILED:{name}: {phases[name].get('error', '')[:500]}", **base)
    if base["counts"]["errors"]:
        return _result(INVALID, f"{base['counts']['errors']} error(s) reported by official validation", **base)
    return _result(VALID, "official parsing, linking and semantic validation completed without errors", **base)
