"""Deterministic ANTLR 4 text for a grammar AST (same input AST -> byte-identical output)."""

from __future__ import annotations

from .grammar import Action, Alt, Block, Grammar, Literal, Not, Range, Rule, RuleRef, SubBlock, SynPred, TokenRef, Wildcard


def element(el) -> str:
    if isinstance(el, RuleRef) or isinstance(el, TokenRef):
        s = el.name
    elif isinstance(el, Literal):
        s = el.text
    elif isinstance(el, Range):
        s = f"{el.lo}..{el.hi}"
    elif isinstance(el, Wildcard):
        s = "."
    elif isinstance(el, Not):
        op = el.operand
        s = "~" + (f"({block(op.block)})" if isinstance(op, SubBlock) else element(op))
    elif isinstance(el, SubBlock):
        s = f"({block(el.block)})"
    elif isinstance(el, (Action, SynPred)):
        raise ValueError("actions and predicates cannot be written to a generated ANTLR 4 grammar")
    else:  # pragma: no cover
        raise TypeError(type(el).__name__)
    return s + el.suffix + ("?" if el.nongreedy else "")


def alt(a: Alt) -> str:
    s = " ".join(element(e) for e in a.elements)
    if a.label:
        s += f" #{a.label}"
    if a.commands:
        s += " -> " + ", ".join(a.commands)
    return s


def block(b: Block) -> str:
    return " | ".join(alt(a) for a in b.alts)


def rule_body(r: Rule) -> str:
    """Canonical one-line text of a rule body (used by patches to state what they expect to replace)."""
    return block(r.block)


def rule(r: Rule) -> str:
    head = ("fragment " if r.fragment else "") + r.name + ":"
    alts = r.block.alts
    if len(alts) == 1:
        return f"{head} {alt(alts[0])};"
    return head + "\n" + "\n".join(("  " if i == 0 else "  | ") + alt(a) for i, a in enumerate(alts)) + ";"


def grammar(g: Grammar, header: list[str]) -> str:
    lines = [f"// {h}" if h else "//" for h in header]
    lines += [f"grammar {g.name};", ""]
    for r in g.rules:
        lines.append(rule(r))
        lines.append("")
    return "\n".join(lines)
