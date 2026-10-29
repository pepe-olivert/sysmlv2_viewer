"""Element-producing rules of an Xtext-generated grammar, derived from its structure.

In Xtext's ANTLR 3 output, a model element contained in another element is parsed by a rule call labelled
``lv_ownedRelatedElement_<i>_<j>=ruleX``; ``ruleX`` returns ``[EObject current=null]`` (it creates an object) and
either builds the object itself or dispatches, through unassigned calls ``this_Y_<k>=ruleY`` to argument-free
object-creating rules, to the rule that does. Following those dispatches gives the *producer* rules: the rules
whose parse-tree node corresponds to one contained model element. Root packages are produced the same way.

``producer_rules`` is used to check that a parse-tree consumer (the viewer extractor) classifies every producer
rule of a grammar release: extracted, kept as a detail, reported as unsupported, or deliberately not extracted.
"""

from __future__ import annotations

import re

from .grammar import Action, Grammar, RuleRef, SubBlock, SynPred, TokenRef

_OWNED = re.compile(r"lv_ownedRelatedElement_\d+_\d+$")
_UNASSIGNED = re.compile(r"this_\w+_\d+$")


def _calls(block, out: list) -> None:
    for alt in block.alts:
        for e in alt.elements:
            if isinstance(e, RuleRef):
                out.append(e)
            elif isinstance(e, (SubBlock, SynPred)) and e.block is not None:
                _calls(e.block, out)


def _creates_object(rule) -> bool:
    return rule.args is None and (rule.returns or "").replace(" ", "") == "EObjectcurrent=null"


def _is_dispatcher(g: Grammar, rule) -> bool:
    """Every alternative of the Xtext body is one unassigned call to an object-creating rule (plus actions)."""
    body = rule.block
    if len(body.alts) == 1 and len(body.alts[0].elements) == 1 and isinstance(body.alts[0].elements[0], SubBlock):
        body = body.alts[0].elements[0].block
    for alt in body.alts:
        core = [e for e in alt.elements if not isinstance(e, Action)]
        while len(core) == 1 and isinstance(core[0], SubBlock) and not core[0].suffix and len(core[0].block.alts) == 1:
            core = [e for e in core[0].block.alts[0].elements if not isinstance(e, Action)]
        if not (len(core) == 1 and isinstance(core[0], RuleRef) and core[0].label and _UNASSIGNED.match(core[0].label)
                and _creates_object(g.rule(core[0].name))):
            return False
    return True


def producer_rules(g: Grammar, root: str = "ruleRootNamespace") -> dict[str, list[str]]:
    """producer rule -> sorted rules that contain it as an owned related element (directly or by dispatch)."""
    owners: dict[str, set] = {}
    for r in g.rules:
        calls: list = []
        _calls(r.block, calls)
        for c in calls:
            if c.label and _OWNED.match(c.label):
                owners.setdefault(c.name, set()).add(r.name)
    owners.setdefault(root, set()).add("<root>")
    producers: dict[str, set] = {}
    todo = list(owners)
    seen = set()
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        rule = g.rule(name)
        if _is_dispatcher(g, rule):
            calls: list = []
            _calls(rule.block, calls)
            for c in calls:
                if c.label and _UNASSIGNED.match(c.label):
                    owners.setdefault(c.name, set()).update(owners[name])
                    todo.append(c.name)
            continue
        producers[name] = owners[name]
    # owners of rules reached by dispatch only are the dispatcher's owners
    return {k: sorted(v) for k, v in sorted(producers.items())}


def token_refs(g: Grammar) -> set:  # pragma: no cover - debugging helper
    out = set()
    for r in g.rules:
        calls: list = []
        _calls(r.block, calls)
        out |= {c.name for c in calls if isinstance(c, TokenRef)}
    return out
