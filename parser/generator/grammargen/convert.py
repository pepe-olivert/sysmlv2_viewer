"""Generic conversion of an Xtext-generated ANTLR 3 grammar into an ANTLR 4 grammar AST.

The conversion is structural (it works on the AST of ``grammar.py``) and release-independent. Each step is a
documented rule; every removal is counted in the conversion diagnostics so the effect is auditable:

  X1  Xtext entry rules ``entryRuleX: ruleX EOF`` are removed, except the entry rule of the grammar's first rule
      (``getFirstRuleName()`` in ``@parser::members``), which is the parser entry point. Every removed entry rule
      must have exactly that shape, otherwise conversion fails.
  X2  Embedded actions ``{..}`` are removed. In Xtext output they only build the EMF model (node-model calls,
      ``createModelElement``, ``set``/``add``); they never influence recognition. Rule ``@init``/``@after``,
      arguments ``[..]``, ``returns [..]``, labels ``x=``/``x+=`` and grammar-level named actions and options are
      removed for the same reason.
  X3  Syntactic predicates ``(..)=>`` are removed. ANTLR 4's adaptive LL(*) prediction explores all viable
      alternatives; where an input is ambiguous it chooses the lowest-numbered alternative and loops/optionals are
      greedy, which is the resolution every Xtext predicate in these grammars selects (the predicated alternative
      is the first one, or the predicate guards entering an optional/loop). This equivalence is a claim that the
      compatibility tests check on corpora; it is not a proof.
  X4  Semantic predicates ``{..}?`` are NOT supported: they can change the language. Conversion fails.
  X5  Block option ``greedy=false`` becomes the ANTLR 4 non-greedy suffix (``(..)*?``). Any other block, rule or
      grammar option the converter does not understand fails the conversion (except the grammar option
      ``superClass``, which names the Xtext runtime base class).
  X6  Terminals listed in the Xtext grammar's ``hidden(..)`` clause are sent to the HIDDEN channel
      (``-> channel(HIDDEN)``); Xtext's parser skips them the same way.
  X7  Empty groups left by X2/X3 are removed (a parser rule left with no elements, such as Xtext's
      ``LifeClass: {SysML::LifeClass};``, is kept as an empty rule so its parse-tree node remains); single-alternative groups without a suffix are inlined; a rule body
      that is a single unsuffixed group is unwrapped. These are language-preserving and do not change parse
      trees (groups create no parse-tree nodes).
  X8  A rule whose top level has two or more alternatives gets ANTLR 4 alternative labels ``#<rule><n>``
      (n = 1..k), the convention of the historical third-party parser, so the generated listener/context API
      keeps the same shape. Labels do not change ``ruleNames`` or parse-tree structure.
  X9  In ``~`` sets, redundant nested parentheses ``~((a|b))`` are flattened (ANTLR 4 requires a flat set).

Release-specific changes are never made here: they are explicit patches (``patches.py``).
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from .grammar import (Action, Alt, Block, Element, Grammar, Literal, Not, Range, Rule, RuleRef, SubBlock, SynPred,
                      TokenRef, Wildcard)


class ConversionError(ValueError):
    pass


ALLOWED_GRAMMAR_OPTIONS = {"superClass"}
ALLOWED_LITERAL_ESCAPES = set("ntrbf\\'\"")


@dataclass
class ConversionReport:
    entry_rule: str = ""
    removed_entry_rules: int = 0
    removed_actions: int = 0
    removed_syntactic_predicates: list = field(default_factory=list)   # [rule, ...] one per predicate
    removed_labels: int = 0
    removed_rule_arguments: int = 0
    removed_rule_signatures: int = 0
    nongreedy_blocks: int = 0
    hidden_terminals: list = field(default_factory=list)
    labeled_rules: int = 0
    epsilon_rules: list = field(default_factory=list)
    parser_rules: int = 0
    lexer_rules: int = 0

    def as_dict(self) -> dict:
        return {
            "entryRule": self.entry_rule,
            "parserRules": self.parser_rules,
            "lexerRules": self.lexer_rules,
            "removedEntryRules": self.removed_entry_rules,
            "removedActions": self.removed_actions,
            "removedSyntacticPredicates": len(self.removed_syntactic_predicates),
            "syntacticPredicatesByRule": dict(sorted(Counter(self.removed_syntactic_predicates).items())),
            "removedLabels": self.removed_labels,
            "removedRuleArguments": self.removed_rule_arguments,
            "removedRuleSignatures": self.removed_rule_signatures,
            "nongreedyBlocks": self.nongreedy_blocks,
            "hiddenTerminals": self.hidden_terminals,
            "rulesWithAlternativeLabels": self.labeled_rules,
            "emptyRules": self.epsilon_rules,
        }


_FIRST_RULE = re.compile(r"getFirstRuleName\s*\(\s*\)\s*\{\s*return\s+\"([A-Za-z_][A-Za-z0-9_]*)\"\s*;\s*\}")


def first_rule_name(g: Grammar) -> str:
    members = g.named_actions.get("@parser::members", "")
    found = _FIRST_RULE.findall(members)
    if len(found) != 1:
        raise ConversionError("cannot determine the first rule: @parser::members has no unique getFirstRuleName()")
    return found[0]


def _is_entry_shape(rule: Rule, target: str) -> bool:
    """entryRuleX: (actions) ruleX (actions) EOF"""
    if len(rule.block.alts) != 1:
        return False
    core = [e for e in rule.block.alts[0].elements if not (isinstance(e, Action) and not e.predicate)]
    return (len(core) == 2 and isinstance(core[0], RuleRef) and core[0].name == target and not core[0].suffix
            and isinstance(core[1], TokenRef) and core[1].name == "EOF" and not core[1].suffix)


def _check_literal(text: str, where: str) -> None:
    body = text[1:-1]
    i = 0
    while i < len(body):
        if body[i] == "\\":
            if i + 1 >= len(body):
                raise ConversionError(f"{where}: dangling escape in literal {text}")
            nxt = body[i + 1]
            if nxt == "u":
                if not re.fullmatch(r"[0-9A-Fa-f]{4}", body[i + 2:i + 6]):
                    raise ConversionError(f"{where}: malformed \\u escape in literal {text}")
                i += 6
                continue
            if nxt not in ALLOWED_LITERAL_ESCAPES:
                raise ConversionError(f"{where}: unsupported escape \\{nxt} in literal {text}")
            i += 2
            continue
        i += 1
    if not body:
        raise ConversionError(f"{where}: empty literal ''")


class _Converter:
    def __init__(self, report: ConversionReport, lexer_names: set[str], parser_names: set[str]):
        self.report = report
        self.lexer_names = lexer_names
        self.parser_names = parser_names
        self.rule = ""

    # -- elements
    def element(self, el: Element) -> list:
        """Convert one element; returns zero or more ANTLR 4 elements (X2/X3 drop, X7 inline)."""
        where = f"rule {self.rule} (line {el.line})"
        if isinstance(el, Action):
            if el.predicate:
                raise ConversionError(f"{where}: semantic predicate {{{el.text.strip()[:60]}}}? is not supported (X4)")
            self.report.removed_actions += 1
            return []
        if isinstance(el, SynPred):
            self.report.removed_syntactic_predicates.append(self.rule)
            return []
        el = copy.copy(el)
        if el.label:
            self.report.removed_labels += 1
            el.label = el.label_op = None
        if isinstance(el, RuleRef):
            if el.name not in self.parser_names:
                raise ConversionError(f"{where}: reference to undefined rule {el.name}")
            if el.args is not None:
                self.report.removed_rule_arguments += 1
                el.args = None
            return [el]
        if isinstance(el, TokenRef):
            if el.args is not None:
                raise ConversionError(f"{where}: arguments on token reference {el.name}")
            if el.name != "EOF" and el.name not in self.lexer_names:
                raise ConversionError(f"{where}: reference to undefined token {el.name}")
            return [el]
        if isinstance(el, Literal):
            _check_literal(el.text, where)
            return [el]
        if isinstance(el, (Range, Wildcard)):
            return [el]
        if isinstance(el, Not):
            return [Not(operand=self.flatten_set(el.operand, where), suffix=el.suffix, line=el.line)]
        if isinstance(el, SubBlock):
            opts = dict(el.block.options)
            nongreedy = False
            if opts:
                if opts == {"greedy": "false"} and el.suffix in ("*", "+", "?"):
                    nongreedy = True
                    self.report.nongreedy_blocks += 1
                else:
                    raise ConversionError(f"{where}: unsupported block options {opts} (X5)")
            blk = self.block(el.block)
            if blk is None:            # nothing recognizable left: the group matched only actions/predicates
                return []
            if not el.suffix and len(blk.alts) == 1:
                return list(blk.alts[0].elements)          # X7 inline
            # (x)? with x a single unsuffixed element -> x? (cosmetic, same ATN)
            if len(blk.alts) == 1 and len(blk.alts[0].elements) == 1:
                inner = blk.alts[0].elements[0]
                if not inner.suffix and not isinstance(inner, Not):
                    inner = copy.copy(inner)
                    inner.suffix, inner.nongreedy = el.suffix, nongreedy
                    return [inner]
            return [SubBlock(block=blk, suffix=el.suffix, nongreedy=nongreedy, line=el.line)]
        raise ConversionError(f"{where}: unsupported element {type(el).__name__}")

    def flatten_set(self, operand, where: str):
        """X9: ~((a|b)) -> ~(a|b); every member must be a literal, range or token."""
        if isinstance(operand, (Literal, Range, TokenRef)):
            return operand
        members = []

        def walk(blk: Block):
            for alt in blk.alts:
                if len(alt.elements) != 1:
                    raise ConversionError(f"{where}: '~' operand is not a set")
                e = alt.elements[0]
                if isinstance(e, SubBlock) and not e.suffix and not e.block.options:
                    walk(e.block)
                elif isinstance(e, (Literal, Range, TokenRef)) and not e.suffix:
                    members.append(e)
                else:
                    raise ConversionError(f"{where}: '~' operand is not a set")

        walk(operand.block)
        return SubBlock(block=Block(alts=[Alt(elements=[m]) for m in members]))

    def block(self, blk: Block) -> Optional[Block]:
        alts = []
        for alt in blk.alts:
            if alt.label or alt.commands:
                raise ConversionError(f"rule {self.rule}: ANTLR 4 labels/commands in an ANTLR 3 source grammar")
            out = []
            for el in alt.elements:
                out.extend(self.element(el))
            alts.append(Alt(elements=out))
        if all(not a.elements for a in alts):
            return None
        return Block(alts=alts)


def _xtext_body(block: Block) -> Block:
    """X7/X8: Xtext wraps every parser rule body in one group; return the Xtext rule's own top-level block.

    Exactly one level is unwrapped, so the top-level alternatives of the output are the top-level alternatives
    of the Xtext rule (``A | B``), while a group inside the body (``{Action} ('null' | '(' ')')``,
    ``x += (A | B)``) stays a group.
    """
    if (len(block.alts) == 1 and len(block.alts[0].elements) == 1 and isinstance(block.alts[0].elements[0], SubBlock)
            and not block.alts[0].elements[0].suffix and not block.alts[0].elements[0].block.options):
        return block.alts[0].elements[0].block
    return block


def convert(src: Grammar, name: str, hidden: list[str]) -> tuple[Grammar, ConversionReport]:
    """Convert an Xtext ANTLR 3 grammar AST into an ANTLR 4 grammar AST called ``name``."""
    report = ConversionReport()
    unknown = set(src.options) - ALLOWED_GRAMMAR_OPTIONS
    if unknown:
        raise ConversionError(f"unsupported grammar options: {sorted(unknown)} (X5)")
    if src.kind != "combined":
        raise ConversionError(f"expected a combined grammar, found a {src.kind} grammar")
    first = first_rule_name(src)
    entry = f"entryRule{first}"
    report.entry_rule = entry
    names = src.rule_names()
    if entry not in names or f"rule{first}" not in names:
        raise ConversionError(f"entry rule {entry} or rule{first} not found")
    lexer_names = {r.name for r in src.rules if r.is_lexer}
    missing_hidden = [h for h in hidden if f"RULE_{h}" not in lexer_names]
    if missing_hidden:
        raise ConversionError(f"hidden terminals not defined in the grammar: {missing_hidden} (X6)")

    kept: list[Rule] = []
    for r in src.rules:
        if r.options:
            raise ConversionError(f"rule {r.name}: unsupported rule options {r.options} (X5)")
        if r.name.startswith("entryRule") and r.name != entry:
            target = "rule" + r.name[len("entryRule"):]
            if not _is_entry_shape(r, target):
                raise ConversionError(f"{r.name} is not an Xtext entry rule of the form '{target} EOF' (X1)")
            report.removed_entry_rules += 1
            continue
        kept.append(r)
    parser_names = {r.name for r in kept if not r.is_lexer}

    conv = _Converter(report, lexer_names, parser_names)
    out = Grammar(name=name)
    for r in kept:
        conv.rule = r.name
        if r.args is not None or r.returns is not None:
            report.removed_rule_signatures += 1
        unknown_actions = set(r.actions) - {"init", "after"}
        if unknown_actions:
            raise ConversionError(f"rule {r.name}: unsupported rule actions {sorted(unknown_actions)}")
        blk = conv.block(r.block if r.is_lexer else _xtext_body(r.block))
        if blk is None:
            # e.g. Xtext 'LifeClass: {SysML::LifeClass};' creates a model object from no input; the rule is kept
            # as an empty rule so that its parse-tree node (and every caller's tree shape) is preserved
            if r.is_lexer:
                raise ConversionError(f"lexer rule {r.name} matches nothing after removing actions")
            report.epsilon_rules.append(r.name)
            blk = Block(alts=[Alt()])
        nr = Rule(name=r.name, block=blk, fragment=r.fragment, line=r.line, comment=r.comment)
        if r.is_lexer:
            report.lexer_rules += 1
            if r.name[len("RULE_"):] in hidden:
                if len(nr.block.alts) != 1:
                    # wrap so that a single command applies to the whole rule
                    nr.block = Block(alts=[Alt(elements=[SubBlock(block=nr.block)])])
                nr.block.alts[-1].commands = ["channel(HIDDEN)"]
                report.hidden_terminals.append(r.name)
        else:
            report.parser_rules += 1
            if r.name != entry and len(nr.block.alts) > 1:
                for i, alt in enumerate(nr.block.alts, 1):
                    alt.label = f"{r.name}{i}"
                report.labeled_rules += 1
        out.rules.append(nr)
    labels = [a.label for r in out.rules for a in r.block.alts if a.label]
    clash = sorted(set(labels) & set(out.rule_names()))
    if clash:
        raise ConversionError(f"alternative labels collide with rule names: {clash}")
    return out, report
