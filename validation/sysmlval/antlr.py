"""Run the generated ANTLR syntax parser on a set of files.

Statuses: ACCEPT (every file parses with zero lexer/parser errors), REJECT,
TOOL_ERROR. ACCEPT is *syntactic* acceptance only: the ANTLR parser performs
no name resolution and checks no semantic constraint, and parses each file
independently.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable, Optional

from . import env as envmod

ACCEPT = "ACCEPT"
REJECT = "REJECT"
TOOL_ERROR = "TOOL_ERROR"

SCOPE = (
    "ANTLR 4 parser (not installed): lexing and parsing of each file independently, entry rule "
    "entryRuleRootNamespace (must reach EOF). No name resolution, no standard library, no semantic constraints."
)

SCOPE_GENERATED = (
    "Project-generated ANTLR 4 parser ({name}, parser/generator): lexing and parsing of each file independently with "
    "the SysMLv2 (or KerMLv2 for .kerml) grammar converted from the Pilot Implementation {tag} Xtext-generated "
    "grammar, entry rule entryRuleRootNamespace (must reach EOF). No name resolution, no standard library, no "
    "semantic constraints. ACCEPT means syntactically acceptable to this grammar, not semantically valid; the "
    "generated parser is not an OMG or Pilot validator."
)

_WORKER = Path(__file__).with_name("antlr_worker.py")


def scope_for(root: Optional[Path]) -> str:
    manifest = envmod.load_provider_manifest(root)
    if manifest is None:
        return SCOPE
    return SCOPE_GENERATED.format(name=manifest["provider"]["name"], tag=manifest["source"]["tag"])


def run_antlr(files: Iterable[Path], validator: Optional[str] = None, timeout: float = 600.0) -> dict:
    files = [Path(f).resolve() for f in files]
    root = envmod.locate_validator(validator)
    mismatch = envmod.toolchain_mismatch(envmod.toolchain_check(root))
    if root is None and not mismatch:
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": SCOPE,
                "reason": f"VALIDATOR_NOT_FOUND: install the parser of the pinned toolchain "
                          f"(python toolchain/install.py) or set {envmod.VALIDATOR_ENV}"}
    scope = scope_for(root) if root else SCOPE
    if mismatch:  # e.g. an old grammar with a new Pilot or library, or modified parser artifacts
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "reason": mismatch}
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "reason": "INPUT_NOT_FOUND: " + ", ".join(missing)}
    started = time.monotonic()
    try:
        proc = subprocess.run([sys.executable, "-I", "-B", str(_WORKER), "--validator", str(root), *map(str, files)],
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "reason": f"TIMEOUT after {timeout:.0f}s"}
    duration = round(time.monotonic() - started, 2)
    try:
        raw = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "durationSeconds": duration,
                "reason": f"WORKER_FAILED: exit {proc.returncode}", "stderrTail": proc.stderr.splitlines()[-30:]}
    if "fatal" in raw:
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "durationSeconds": duration,
                "reason": f"{raw['fatal']}: {raw['traceback'].strip().splitlines()[-1]}"}

    out_files = []
    for entry in raw["files"]:
        out_files.append({"path": envmod.rel(Path(entry["file"])), "dialect": entry["dialect"],
                          "completed": entry["completed"], "accepted": entry["completed"] and not entry["errors"],
                          "errors": entry["errors"], **({"exception": entry["exception"]} if "exception" in entry else {})})
    if not all(f["completed"] for f in out_files):
        return {"tool": "antlr", "status": TOOL_ERROR, "scope": scope, "durationSeconds": duration,
                "reason": "PARSER_EXCEPTION", "files": out_files}
    n_err = sum(len(f["errors"]) for f in out_files)
    status = ACCEPT if n_err == 0 else REJECT
    return {"tool": "antlr", "status": status, "scope": scope, "durationSeconds": duration,
            "reason": "all files parsed without syntax errors" if status == ACCEPT else f"{n_err} syntax error(s)",
            "files": out_files, "counts": {"errors": n_err}}
