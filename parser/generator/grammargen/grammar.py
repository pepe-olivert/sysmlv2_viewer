"""Structured reader for ANTLR grammar files (the subset used by Xtext-generated ANTLR 3 grammars and by the
ANTLR 4 grammars this generator writes).

The reader builds a small AST; it never edits grammar text. Anything outside the supported subset raises
``GrammarSyntaxError`` with a line number instead of being skipped.

Supported:
  grammar header (``grammar X;``, ``lexer grammar``/``parser grammar``), ``options {..}``, named actions
  (``@x {..}``, ``@lexer::header {..}``), parser and lexer rules (``fragment`` too), rule arguments ``[..]``,
  ``returns [..]``, rule ``options``/``@init``/``@after``, alternatives, labels (``x=``, ``x+=``), rule and token
  references with arguments, literals, ranges ``'a'..'z'``, ``~`` sets, ``.``, sub-blocks with ``options {..} :``,
  EBNF suffixes ``? * +``, actions ``{..}``, semantic predicates ``{..}?`` (``=>`` gated), syntactic predicates
  ``(..)=>``; ANTLR 4 only: alternative labels ``#x``, lexer commands ``-> a, b(c)``, non-greedy suffixes ``*? +? ??``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Union


class GrammarSyntaxError(ValueError):
    pass


# -- AST -------------------------------------------------------------------------------------------------------------

@dataclass
class Element:
    suffix: str = ""          # '', '?', '*', '+'
    nongreedy: bool = False   # ANTLR 4 '*?' etc. (ANTLR 3: options {greedy=false;} on a block)
    label: Optional[str] = None
    label_op: Optional[str] = None  # '=' or '+='
    line: int = 0


@dataclass
class RuleRef(Element):
    name: str = ""
    args: Optional[str] = None


@dataclass
class TokenRef(Element):
    name: str = ""
    args: Optional[str] = None


@dataclass
class Literal(Element):
    text: str = ""            # including the quotes, escapes kept verbatim


@dataclass
class Range(Element):
    lo: str = ""
    hi: str = ""


@dataclass
class Not(Element):
    operand: Optional["Atom"] = None


@dataclass
class Wildcard(Element):
    pass


@dataclass
class Action(Element):
    text: str = ""
    predicate: bool = False   # {..}?
    gated: bool = False       # {..}?=>


@dataclass
class SynPred(Element):
    block: Optional["Block"] = None


@dataclass
class SubBlock(Element):
    block: Optional["Block"] = None


Atom = Union[RuleRef, TokenRef, Literal, Range, Not, Wildcard, Action, SynPred, SubBlock]


@dataclass
class Alt:
    elements: list = field(default_factory=list)
    label: Optional[str] = None      # ANTLR 4 '#label'
    commands: list = field(default_factory=list)  # ANTLR 4 lexer commands ('channel(HIDDEN)', 'skip')


@dataclass
class Block:
    alts: list = field(default_factory=list)
    options: dict = field(default_factory=dict)


@dataclass
class Rule:
    name: str
    block: Block
    fragment: bool = False
    args: Optional[str] = None
    returns: Optional[str] = None
    options: dict = field(default_factory=dict)
    actions: dict = field(default_factory=dict)   # init / after / ...
    line: int = 0
    comment: Optional[str] = None                 # '// Rule X' comment preceding the rule (provenance only)

    @property
    def is_lexer(self) -> bool:
        return self.name[:1].isupper()


@dataclass
class Grammar:
    name: str
    kind: str = "combined"                         # combined | lexer | parser
    options: dict = field(default_factory=dict)
    named_actions: dict = field(default_factory=dict)  # '@parser::members' -> text
    rules: list = field(default_factory=list)

    def rule(self, name: str) -> Rule:
        for r in self.rules:
            if r.name == name:
                return r
        raise KeyError(name)

    def rule_names(self) -> list[str]:
        return [r.name for r in self.rules]


# -- tokenizer ---------------------------------------------------------------------------------------------------------

@dataclass
class Tok:
    kind: str     # ID, STRING, ACTION, ARG, CHARSET, PUNCT, EOF
    text: str
    line: int


_PUNCT = ["::", "=>", "+=", "..", "->", ":", ";", "|", "(", ")", "?", "*", "+", "=", "~", ".", "@", "#", ",", "<", ">"]
_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _skip_java_literal(src: str, i: int) -> int:
    """``src[i]`` is a quote inside embedded target code; return the index after the literal."""
    q = src[i]
    i += 1
    while i < len(src):
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if c == q:
            return i + 1
        if c == "\n":
            break
        i += 1
    raise GrammarSyntaxError(f"unterminated literal in embedded code at offset {i}")


def _read_nested(src: str, i: int, open_: str, close: str, line: int) -> tuple[str, int]:
    """Read ``{..}`` / ``[..]`` target code with nesting, Java strings and comments. Returns (inner text, end)."""
    depth = 0
    start = i
    while i < len(src):
        c = src[i]
        if c in "\"'":
            i = _skip_java_literal(src, i)
            continue
        if src.startswith("//", i):
            nl = src.find("\n", i)
            i = len(src) if nl < 0 else nl
            continue
        if src.startswith("/*", i):
            end = src.find("*/", i + 2)
            if end < 0:
                raise GrammarSyntaxError(f"line {line}: unterminated comment in embedded code")
            i = end + 2
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return src[start + 1:i], i + 1
        i += 1
    raise GrammarSyntaxError(f"line {line}: unterminated '{open_}' block")


def tokenize(src: str, antlr4: bool = False) -> list[Tok]:
    toks: list[Tok] = []
    i, line, n = 0, 1, len(src)
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c in " \t\r\f":
            i += 1
            continue
        if src.startswith("//", i):
            nl = src.find("\n", i)
            i = n if nl < 0 else nl
            continue
        if src.startswith("/*", i):
            end = src.find("*/", i + 2)
            if end < 0:
                raise GrammarSyntaxError(f"line {line}: unterminated comment")
            line += src.count("\n", i, end)
            i = end + 2
            continue
        if c == "'":
            j = i + 1
            while j < n and src[j] != "'":
                if src[j] == "\n":
                    raise GrammarSyntaxError(f"line {line}: newline in literal")
                j += 2 if src[j] == "\\" else 1
            if j >= n:
                raise GrammarSyntaxError(f"line {line}: unterminated literal")
            toks.append(Tok("STRING", src[i:j + 1], line))
            i = j + 1
            continue
        if c == "{":
            text, j = _read_nested(src, i, "{", "}", line)
            kind = "ACTION"
            if j < n and src[j] == "?":
                kind, j = "PRED", j + 1
            toks.append(Tok(kind, text, line))
            line += src.count("\n", i, j)
            i = j
            continue
        if c == "[":
            if antlr4:
                # ANTLR 4 lexer char set [a-z]; no nesting, backslash escapes
                j = i + 1
                while j < n and src[j] != "]":
                    j += 2 if src[j] == "\\" else 1
                toks.append(Tok("CHARSET", src[i:j + 1], line))
                i = j + 1
                continue
            text, j = _read_nested(src, i, "[", "]", line)
            toks.append(Tok("ARG", text, line))
            line += src.count("\n", i, j)
            i = j
            continue
        m = _ID.match(src, i)
        if m:
            toks.append(Tok("ID", m.group(), line))
            i = m.end()
            continue
        for p in _PUNCT:
            if src.startswith(p, i):
                toks.append(Tok("PUNCT", p, line))
                i += len(p)
                break
        else:
            raise GrammarSyntaxError(f"line {line}: unexpected character {c!r}")
    toks.append(Tok("EOF", "", line))
    return toks


# -- parser ------------------------------------------------------------------------------------------------------------

class _Parser:
    def __init__(self, src: str, antlr4: bool):
        self.src = src
        self.antlr4 = antlr4
        self.toks = tokenize(src, antlr4)
        self.pos = 0
        self.lines = src.splitlines()

    # helpers
    @property
    def tok(self) -> Tok:
        return self.toks[self.pos]

    def peek(self, k: int = 1) -> Tok:
        return self.toks[min(self.pos + k, len(self.toks) - 1)]

    def at(self, kind: str, text: Optional[str] = None) -> bool:
        t = self.tok
        return t.kind == kind and (text is None or t.text == text)

    def accept(self, kind: str, text: Optional[str] = None) -> Optional[Tok]:
        if self.at(kind, text):
            t = self.tok
            self.pos += 1
            return t
        return None

    def expect(self, kind: str, text: Optional[str] = None) -> Tok:
        t = self.accept(kind, text)
        if t is None:
            want = text or kind
            raise GrammarSyntaxError(f"line {self.tok.line}: expected {want!r}, found {self.tok.text or self.tok.kind!r}")
        return t

    @staticmethod
    def parse_options(text: str, line: int) -> dict:
        out = {}
        for part in (p.strip() for p in text.split(";")):
            if not part:
                continue
            if "=" not in part:
                raise GrammarSyntaxError(f"line {line}: malformed option {part!r}")
            k, v = (s.strip() for s in part.split("=", 1))
            out[k] = v
        return out

    def rule_comment(self, line: int) -> Optional[str]:
        """The '// Rule X' / '// Entry rule X' comment directly above a rule (Xtext provenance)."""
        k = line - 2
        while k >= 0 and not self.lines[k].strip():
            k -= 1
        if k >= 0 and self.lines[k].strip().startswith("//"):
            return self.lines[k].strip()[2:].strip()
        return None

    # grammar
    def grammar(self) -> Grammar:
        kind = "combined"
        if self.at("ID", "lexer") or self.at("ID", "parser"):
            kind = self.tok.text
            self.pos += 1
        self.expect("ID", "grammar")
        g = Grammar(self.expect("ID").text, kind)
        self.expect("PUNCT", ";")
        while True:
            if self.at("ID", "options") and self.peek().kind == "ACTION":
                self.pos += 1
                t = self.expect("ACTION")
                g.options.update(self.parse_options(t.text, t.line))
            elif self.at("ID", "tokens") and self.peek().kind == "ACTION":
                raise GrammarSyntaxError(f"line {self.tok.line}: 'tokens {{..}}' section is not supported")
            elif self.at("PUNCT", "@"):
                self.pos += 1
                name = self.expect("ID").text
                if self.accept("PUNCT", "::"):
                    name += "::" + self.expect("ID").text
                g.named_actions["@" + name] = self.expect("ACTION").text
            else:
                break
        while not self.at("EOF"):
            g.rules.append(self.rule())
        names = g.rule_names()
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise GrammarSyntaxError(f"duplicate rule definitions: {', '.join(dup)}")
        return g

    def rule(self) -> Rule:
        frag = bool(self.accept("ID", "fragment"))
        start = self.expect("ID")
        r = Rule(start.text, Block(), fragment=frag, line=start.line, comment=self.rule_comment(start.line))
        if self.at("ARG"):
            r.args = self.expect("ARG").text
        if self.accept("ID", "returns"):
            r.returns = self.expect("ARG").text
        if self.at("ID", "throws"):
            raise GrammarSyntaxError(f"line {self.tok.line}: 'throws' clause is not supported")
        while True:
            if self.at("ID", "options") and self.peek().kind == "ACTION":
                self.pos += 1
                t = self.expect("ACTION")
                r.options.update(self.parse_options(t.text, t.line))
            elif self.at("PUNCT", "@"):
                self.pos += 1
                name = self.expect("ID").text
                r.actions[name] = self.expect("ACTION").text
            else:
                break
        self.expect("PUNCT", ":")
        r.block = self.block(top=True)
        self.expect("PUNCT", ";")
        return r

    def block(self, top: bool = False) -> Block:
        b = Block()
        b.alts.append(self.alt(top))
        while self.accept("PUNCT", "|"):
            b.alts.append(self.alt(top))
        return b

    def alt(self, top: bool) -> Alt:
        a = Alt()
        while not (self.at("PUNCT", "|") or self.at("PUNCT", ")") or self.at("PUNCT", ";") or self.at("EOF")
                   or self.at("PUNCT", "#") or self.at("PUNCT", "->")):
            a.elements.append(self.element())
        if self.at("PUNCT", "#"):
            if not (self.antlr4 and top):
                raise GrammarSyntaxError(f"line {self.tok.line}: alternative label outside an ANTLR 4 rule's top level")
            self.pos += 1
            a.label = self.expect("ID").text
        if self.at("PUNCT", "->"):
            if not self.antlr4:
                raise GrammarSyntaxError(f"line {self.tok.line}: lexer commands are ANTLR 4 syntax")
            self.pos += 1
            while True:
                cmd = self.expect("ID").text
                if self.accept("PUNCT", "("):
                    cmd += "(" + self.expect("ID").text + ")"
                    self.expect("PUNCT", ")")
                a.commands.append(cmd)
                if not self.accept("PUNCT", ","):
                    break
        return a

    def element(self) -> Element:
        label = label_op = None
        if self.at("ID") and self.peek().kind == "PUNCT" and self.peek().text in ("=", "+="):
            label = self.expect("ID").text
            label_op = self.expect("PUNCT").text
        el = self.atom()
        el.label, el.label_op = label, label_op
        if isinstance(el, (Action, SynPred)):
            if label:
                raise GrammarSyntaxError(f"line {el.line}: label on an action or predicate")
            return el
        if self.at("PUNCT") and self.tok.text in ("?", "*", "+"):
            el.suffix = self.tok.text
            self.pos += 1
            if self.antlr4 and self.at("PUNCT", "?"):
                el.nongreedy = True
                self.pos += 1
        return el

    def atom(self) -> Element:
        t = self.tok
        if t.kind == "ACTION":
            self.pos += 1
            return Action(text=t.text, line=t.line)
        if t.kind == "PRED":
            self.pos += 1
            gated = bool(self.accept("PUNCT", "=>"))
            return Action(text=t.text, predicate=True, gated=gated, line=t.line)
        if t.kind == "STRING":
            self.pos += 1
            if self.accept("PUNCT", ".."):
                hi = self.expect("STRING")
                return Range(lo=t.text, hi=hi.text, line=t.line)
            return Literal(text=t.text, line=t.line)
        if t.kind == "CHARSET":
            raise GrammarSyntaxError(f"line {t.line}: ANTLR 4 character sets [..] are not supported by this reader")
        if t.kind == "ID":
            self.pos += 1
            args = self.expect("ARG").text if self.at("ARG") else None
            if t.text[0].isupper():
                return TokenRef(name=t.text, args=args, line=t.line)
            return RuleRef(name=t.text, args=args, line=t.line)
        if t.kind == "PUNCT" and t.text == "~":
            self.pos += 1
            operand = self.atom()
            if not isinstance(operand, (Literal, SubBlock, Range, TokenRef)):
                raise GrammarSyntaxError(f"line {t.line}: unsupported operand of '~'")
            return Not(operand=operand, line=t.line)
        if t.kind == "PUNCT" and t.text == ".":
            self.pos += 1
            return Wildcard(line=t.line)
        if t.kind == "PUNCT" and t.text == "(":
            self.pos += 1
            opts = {}
            if self.at("ID", "options") and self.peek().kind == "ACTION":
                self.pos += 1
                o = self.expect("ACTION")
                opts = self.parse_options(o.text, o.line)
                self.expect("PUNCT", ":")
            blk = self.block()
            blk.options = opts
            self.expect("PUNCT", ")")
            if self.accept("PUNCT", "=>"):
                return SynPred(block=blk, line=t.line)
            return SubBlock(block=blk, line=t.line)
        raise GrammarSyntaxError(f"line {t.line}: unexpected {t.text or t.kind!r} in rule body")


def parse_grammar(src: str, antlr4: bool = False) -> Grammar:
    """Parse grammar text. ``antlr4`` enables ANTLR 4 syntax (labels '#', lexer commands, non-greedy suffixes)."""
    return _Parser(src, antlr4).grammar()
