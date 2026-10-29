"""Command line interface.

    python -m sysml_ir extract [--out FILE] [--model-dir DIR] [--validator PATH] [--config FILE]
    python -m sysml_ir report  [...]          # human-readable extraction report
    python -m sysml_ir serve   [--port 8765] [...]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

from .config import load_config, toolchain_check
from .pipeline import build_ir
from .validator_adapter import SysMLv2ParserAdapter, ValidatorNotFoundError


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", type=Path, help="viewer.config.json (default: viewer.config.json at the repository root)")
    p.add_argument("--model-dir", help="directory with .sysml files (overrides the config)")
    p.add_argument("--validator", help="python root of the generated ANTLR parser (or SYSML_VALIDATOR_PATH)")
    p.add_argument("--library", help="path to sysml.library of the SysML v2 standard library (or SYSML_LIBRARY_PATH)")
    p.add_argument("--no-library", action="store_true", help="do not load the SysML v2 standard library")


def format_report(ir: dict, library_diagnostics: Optional[list] = None) -> str:
    s = ir["summary"]
    lines = [
        f"Model: {ir['model']['name']}  (schema {ir['schemaVersion']})",
        f"Parser: {ir['generator']['parser'].get('grammarOrigin') or ir['generator']['parser']['grammar']}",
        f"Files discovered: {s['filesDiscovered']}   parsed: {s['filesParsed']}   "
        f"without syntax errors: {s['filesParsedWithoutErrors']}   with syntax errors: {s['filesWithSyntaxErrors']}",
        f"Elements: {s['elements']}   Relationships: {s['relationships']}   "
        f"resolved: {s['relationshipsResolved']}   unresolved/partial/ambiguous/library: {s['relationshipsUnresolved']}",
        f"Parse errors: {s['parseErrors']}   Semantic errors: {s['semanticErrors']}   "
        f"Semantic warnings: {s['semanticWarnings']}   Unsupported constructs: {s['unsupportedConstructs']}",
        f"System roots: {', '.join(s['systemRoots']) or '(none)'}",
        "",
        "Diagnostics:",
    ]
    for d in ir["diagnostics"]:
        where = f"{d.get('file', '')}:{d.get('line', '')}:{d.get('column', '')}" if d.get("file") else "-"
        lines.append(f"  [{d['severity']:7}] {d['code']:30} {where:28} {d['message']}")
    if library_diagnostics:
        by_code = Counter(d.code for d in library_diagnostics)
        lines += ["", "Standard library extraction (not part of the model diagnostics): "
                  + ", ".join(f"{code} {n}" for code, n in sorted(by_code.items()))]
        for d in library_diagnostics:
            if d.code == "UNSUPPORTED_CONSTRUCT":
                lines.append(f"  [{d.severity:7}] {d.code:30} {d.file}:{d.line}  {d.message}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sysml_ir", description="SysML v2 model extraction for the SysML v2 viewer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ex = sub.add_parser("extract", help="write the intermediate representation as JSON")
    _common(p_ex)
    p_ex.add_argument("--out", type=Path, help="output file (default: stdout)")
    p_rep = sub.add_parser("report", help="print an extraction diagnostics report")
    _common(p_rep)
    p_srv = sub.add_parser("serve", help="serve the API and the built frontend")
    _common(p_srv)
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)

    try:
        config = load_config(args.config, args.model_dir, args.validator, args.library, args.no_library)
        adapter = SysMLv2ParserAdapter(config.validator_path, search_from=config.base_dir)
        tc = toolchain_check(config, adapter.python_root)
        if tc is not None and not tc["consistent"]:
            # never extract with a parser and library of different release lines
            print("error: TOOLCHAIN_MISMATCH: " + "; ".join(tc["problems"]), file=sys.stderr)
            return 3
        if args.cmd == "serve":
            from .server import serve

            return serve(config, args.host, args.port)
        library_diagnostics: list = []
        ir = build_ir(config, adapter, library_diagnostics=library_diagnostics)
    except ValidatorNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.cmd == "extract":
        text = json.dumps(ir, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out} ({ir['summary']['elements']} elements, "
                  f"{ir['summary']['relationships']} relationships)", file=sys.stderr)
        else:
            sys.stdout.write(text)
    else:
        if tc is not None:
            print(f"Toolchain: release {tc['release']}, parser and standard library consistent")
        print(format_report(ir, library_diagnostics))
    return 0
