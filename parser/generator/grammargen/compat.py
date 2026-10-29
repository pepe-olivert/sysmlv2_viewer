"""Differential comparison of two parser providers on the same inputs (parse-tree level).

Contract checked per file (``compare_trees``):
  * identical canonical parse tree (rule names, nesting, token text and positions, error nodes),
  * identical hidden-channel token sequence (whitespace and notes),
  * identical syntax-error positions (source, line, column, offending text).
Error message wording is reported but not part of the contract (see tree_worker.py).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Optional

WORKER = Path(__file__).with_name("tree_worker.py")


def run_worker(root: Path, files: list[Path], keep_trees: bool = False, timeout: float = 3600) -> dict:
    args = [sys.executable, "-I", "-B", str(WORKER), "--root", str(root), *(["--keep-trees"] if keep_trees else []),
            *map(str, files)]
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        raise RuntimeError(f"tree worker failed for {root}: {r.stderr.strip()[-2000:]}") from None
    if "fatal" in out:
        raise RuntimeError(f"tree worker for {root}: {out['fatal']}: {out['traceback'][-1000:]}")
    return out["files"]


def _positions(errors: list) -> list:
    return [e[:4] for e in errors]


def _first_difference(a: list, b: list) -> dict:
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return {"index": i, "reference": x, "candidate": y, "referenceContext": a[max(0, i - 3):i + 3],
                    "candidateContext": b[max(0, i - 3):i + 3]}
    return {"index": min(len(a), len(b)), "reference": a[len(b):len(b) + 1], "candidate": b[len(a):len(a) + 1]}


def compare_trees(reference: Path, candidate: Path, files: Iterable[Path], base: Optional[Path] = None,
                  chunk: int = 40) -> dict:
    files = [Path(f).resolve() for f in files]
    ref, cand = {}, {}
    for i in range(0, len(files), chunk):
        part = files[i:i + chunk]
        ref.update(run_worker(reference, part))
        cand.update(run_worker(candidate, part))

    def name(f: str) -> str:
        try:
            return Path(f).relative_to(base).as_posix() if base else f
        except ValueError:
            return f

    rows, rules_used = [], set()
    for f in map(str, files):
        a, b = ref[f], cand[f]
        row = {"file": name(f), "dialect": a["dialect"]}
        if "exception" in a or "exception" in b:
            row.update({"status": "TOOL_ERROR", "referenceException": a.get("exception", "")[-500:],
                        "candidateException": b.get("exception", "")[-500:]})
        else:
            rules_used |= set(a["rulesUsed"])
            same_tree = a["treeSha256"] == b["treeSha256"]
            same_hidden = a["hiddenSha256"] == b["hiddenSha256"]
            same_errors = _positions(a["errors"]) == _positions(b["errors"])
            row.update({"status": "IDENTICAL" if same_tree and same_hidden and same_errors else "DIFFERENT",
                        "treeSha256": b["treeSha256"], "nodes": b["nodes"],
                        "syntaxErrors": len(b["errors"]), "referenceSyntaxErrors": len(a["errors"]),
                        "sameTree": same_tree, "sameHiddenTokens": same_hidden, "sameErrorPositions": same_errors,
                        "sameErrorMessages": [e[4] for e in a["errors"]] == [e[4] for e in b["errors"]]})
            if not same_tree:
                ta = run_worker(reference, [Path(f)], keep_trees=True)[f]["tree"]
                tb = run_worker(candidate, [Path(f)], keep_trees=True)[f]["tree"]
                row["firstTreeDifference"] = _first_difference(ta, tb)
            if not same_errors:
                row["referenceErrors"], row["candidateErrors"] = a["errors"][:5], b["errors"][:5]
        rows.append(row)
    counts = {s: sum(r["status"] == s for r in rows) for s in ("IDENTICAL", "DIFFERENT", "TOOL_ERROR")}
    return {"files": len(rows), "counts": counts, "ok": counts["IDENTICAL"] == len(rows) and bool(rows),
            "rulesExercised": sorted(rules_used), "rows": rows}


# -- grammar level ------------------------------------------------------------------------------------------------------

def _normalize_block(b):
    from .grammar import Alt, Block

    alts = []
    for a in b.alts:
        els = []
        for e in a.elements:
            els.extend(_normalize_element(e))
        alts.append(Alt(elements=els))
    return Block(alts=alts)


def _normalize_element(e):
    """Inline unsuffixed single-alternative groups and fold (x)? into x? (language- and tree-preserving)."""
    import copy

    from .grammar import Not, SubBlock

    e = copy.copy(e)
    if isinstance(e, SubBlock):
        b = _normalize_block(e.block)
        if not e.suffix and len(b.alts) == 1:
            return b.alts[0].elements
        if len(b.alts) == 1 and len(b.alts[0].elements) == 1:
            inner = b.alts[0].elements[0]
            if not inner.suffix and not isinstance(inner, Not):
                inner = copy.copy(inner)
                inner.suffix, inner.nongreedy = e.suffix, e.nongreedy
                return [inner]
        e.block = b
    return [e]


def normalized_rules(g) -> dict:
    """rule name -> (canonical body without labels/commands, alternative labels, lexer commands)."""
    from . import emit
    from .grammar import SubBlock

    out = {}
    for r in g.rules:
        b = _normalize_block(r.block)
        while (len(b.alts) == 1 and len(b.alts[0].elements) == 1 and isinstance(b.alts[0].elements[0], SubBlock)
               and not b.alts[0].elements[0].suffix):
            b = b.alts[0].elements[0].block
        labels = [a.label for a in r.block.alts]
        commands = [c for a in r.block.alts for c in a.commands]
        for a in b.alts:
            a.label, a.commands = None, []
        out[r.name] = (emit.block(b), labels, commands)
    return out


def compare_grammars(reference_text: str, candidate_text: str) -> dict:
    """Rule-by-rule structural comparison of two ANTLR 4 grammars.

    Lexer rules of the reference that only name a keyword literal (``K_DEPENDENCY: 'dependency';``) are
    vocabulary declarations: parser rules use the literal either way, so they are listed but not compared.
    """
    from .grammar import Literal, parse_grammar

    ref, cand = parse_grammar(reference_text, antlr4=True), parse_grammar(candidate_text, antlr4=True)
    keyword_tokens = sorted(r.name for r in ref.rules if r.is_lexer and len(r.block.alts) == 1
                            and len(r.block.alts[0].elements) == 1
                            and isinstance(r.block.alts[0].elements[0], Literal) and not r.block.alts[0].commands)
    nr, nc = normalized_rules(ref), normalized_rules(cand)
    compared = [n for n in nc if n in nr]
    body_diff = [{"rule": n, "reference": nr[n][0], "candidate": nc[n][0]} for n in compared if nr[n][0] != nc[n][0]]
    label_diff = [n for n in compared if nr[n][1] != nc[n][1]]
    command_diff = [n for n in compared if nr[n][2] != nc[n][2]]
    return {
        "referenceRules": len(nr), "candidateRules": len(nc), "comparedRules": len(compared),
        "onlyInReference": sorted(set(nr) - set(nc) - set(keyword_tokens)),
        "onlyInCandidate": sorted(set(nc) - set(nr)),
        "referenceKeywordTokenDeclarations": len(keyword_tokens),
        "bodyDifferences": body_diff, "alternativeLabelDifferences": label_diff,
        "lexerCommandDifferences": command_diff,
    }
