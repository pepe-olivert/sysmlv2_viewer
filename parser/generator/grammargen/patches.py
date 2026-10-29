"""Release-specific grammar patches.

A patch is a JSON file in ``parser/generator/patches/`` that replaces the body of one converted rule. It states
the exact canonical text it expects to replace (``expect``), so a patch can never silently apply to a rule that
upstream has changed: a mismatch fails generation and the patch must be reviewed for the new release.

Required fields: id, title, rule, grammars, expect, replacement, reason, sourceReleases, compatibilityImpact, tests.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import emit
from .grammar import Grammar, GrammarSyntaxError, parse_grammar

PATCH_DIR = Path(__file__).resolve().parents[1] / "patches"
REQUIRED = ("id", "title", "rule", "grammars", "expect", "replacement", "reason", "sourceReleases",
            "compatibilityImpact", "tests")


class PatchError(ValueError):
    pass


def load_patch(patch_id: str, patch_dir: Path = PATCH_DIR) -> dict:
    path = patch_dir / f"{patch_id}.json"
    if not path.is_file():
        raise PatchError(f"patch {patch_id} not found ({path})")
    patch = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if k not in patch]
    if missing:
        raise PatchError(f"patch {patch_id} lacks required fields {missing}")
    if patch["id"] != patch_id:
        raise PatchError(f"patch file {path.name} declares id {patch['id']}")
    return patch


def apply_patch(g: Grammar, patch: dict, release: str) -> dict:
    """Apply ``patch`` to grammar ``g`` in place; returns an application record."""
    if g.name not in patch["grammars"]:
        return {"id": patch["id"], "grammar": g.name, "applied": False, "reason": "grammar not targeted"}
    if release not in patch["sourceReleases"]:
        raise PatchError(f"patch {patch['id']} is not declared for source release {release}; "
                         f"review it against this release and add the release to sourceReleases")
    try:
        target = g.rule(patch["rule"])
    except KeyError:
        raise PatchError(f"patch {patch['id']}: rule {patch['rule']} not found in {g.name}") from None
    before = emit.rule_body(target)
    if before != patch["expect"]:
        raise PatchError(f"patch {patch['id']}: {g.name}.{patch['rule']} differs from the expected upstream form\n"
                         f"  expected: {patch['expect']}\n  found:    {before}")
    try:
        repl = parse_grammar(f"grammar P; {patch['rule']}: {patch['replacement']};", antlr4=True).rules[0]
    except GrammarSyntaxError as e:
        raise PatchError(f"patch {patch['id']}: replacement does not parse: {e}") from None
    target.block = repl.block
    return {"id": patch["id"], "grammar": g.name, "rule": patch["rule"], "applied": True,
            "before": before, "after": emit.rule_body(target)}
