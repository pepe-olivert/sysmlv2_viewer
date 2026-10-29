"""Extraction accounting: parse files with ONE parser provider and print the extraction as JSON.

    python -B -m sysml_ir.accounting --validator ROOT [--drop-rule RULE] FILE...      (cwd: backend)

For every file it also reports ``unaccounted``: parse-tree nodes of element-producing rules (the release's
producer list) that the extractor classifies as elements but for which no element starts at that node, i.e.
silent extraction loss. ``--drop-rule`` removes a rule from the extractor tables (negative control for tests).

Generated parsers of every release use the same package name (``sysml_parser``, as written by the
generator), so each release must run in its own process.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from antlr4.tree.Tree import TerminalNode

from . import coverage, extractor
from .extractor import extract
from .validator_adapter import SysMLv2ParserAdapter


def _rules(tree, names) -> set:
    out, stack = set(), [tree]
    while stack:
        n = stack.pop()
        if not isinstance(n, TerminalNode):
            out.add(names[n.getRuleIndex()])
            stack.extend(n.getChildren() if n.children else [])
    return out


def qn(el):
    parts = []
    while el is not None:
        parts.append(el.name or el.short_name or f"<{el.kind}@{el.location.line}:{el.location.column}>")
        el = el.owner
    return "::".join(reversed(parts))


def unaccounted(tree, rule_names, producers: set, elements) -> list:
    starts = {(e.location.line, e.location.column) for e in elements}
    missing, stack = [], [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, TerminalNode):
            continue
        name = rule_names[node.getRuleIndex()]
        if name in producers and node.start is not None and (node.start.line, node.start.column + 1) not in starts:
            missing.append([name, node.start.line, node.start.column + 1])
        stack.extend(node.getChildren() if node.children else [])
    return sorted(missing, key=lambda m: (m[1], m[2]))


def main(argv):
    sys.setrecursionlimit(20000)
    opts = {"--validator", "--drop-rule"}
    root = argv[argv.index("--validator") + 1]
    files = [a for i, a in enumerate(argv) if a not in opts and argv[i - 1] not in opts]
    adapter = SysMLv2ParserAdapter(root)
    release = (adapter.manifest or {}).get("release", "2024-04.1")
    producer_lists = coverage.load_producers(release)["producers"]
    # rules the extractor promises to turn into elements (from the unmodified tables)
    promised = {d: {r for r in rules if coverage.handling(r, d)[0] == "element" and r not in coverage.HANDLED_ELEMENTS}
                for d, rules in producer_lists.items()}
    if "--drop-rule" in argv:
        dropped = argv[argv.index("--drop-rule") + 1]
        for table in (extractor.USAGE_RULES, extractor.DEFINITION_RULES, extractor.PACKAGE_RULES):
            table.pop(dropped, None)
    out = {"provider": adapter.info(), "release": release, "files": {}}
    for f in files:
        dialect = "kerml" if f.endswith(".kerml") else "sysml"
        res = adapter.parse_text(Path(f).read_text(encoding="utf-8"), dialect)
        ex = extract(res, Path(f).name, adapter.listener_for(dialect))
        loc = lambda l: [l.line, l.column, l.end_line, l.end_column]
        out["files"][Path(f).name] = {
            "syntaxErrors": [[e.line, e.column, e.message] for e in res.errors],
            "elements": [{"qn": qn(e), "kind": e.kind, "category": e.category, "keyword": e.keyword,
                          "owner": qn(e.owner) if e.owner else None, "location": loc(e.location),
                          "modifiers": e.modifiers, "multiplicity": e.multiplicity,
                          "value": e.value, "details": {k: v for k, v in e.details.items()},
                          "documentation": e.documentation} for e in ex.elements],
            "relationships": [{"type": r.type, "owner": qn(r.owner) if r.owner else None,
                               "source": qn(r.source) if r.source else None,
                               "target": qn(r.target) if r.target else None,
                               "sourceRef": r.source_ref.to_json() if r.source_ref else None,
                               "targetRef": r.target_ref.to_json() if r.target_ref else None,
                               "attributes": r.attributes, "location": loc(r.location)} for r in ex.relationships],
            "diagnostics": [[d.severity, d.code, d.message, d.line, d.column] for d in ex.diagnostics],
            "rulesUsed": sorted(_rules(res.tree, res.parser.ruleNames)),
            "unaccounted": unaccounted(res.tree, res.parser.ruleNames, promised[dialect], ex.elements),
        }
    print(json.dumps(out, default=str))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main(sys.argv[1:])
