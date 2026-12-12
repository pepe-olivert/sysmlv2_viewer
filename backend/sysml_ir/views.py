"""Views (SysML v2 ``view``): what each view usage exposes, filtered, and how it is rendered.

Runs after name resolution. For every view usage of the model it records ``details["view"]``::

    {"rendering": "Views::asInterconnectionDiagram" | None,   # resolved rendering (or as written if unresolved)
     "exposes": [relationship ids],                           # the view's Expose relationships
     "filters": [{"text", "declaredIn", "supported", "reason"?}],
     "members": [element ids]}                                # exposed elements that pass every supported filter

Semantics implemented (a documented subset of SysML v2 8.4.13 / 7.26):

* ``expose X::*`` exposes the members owned by X (all visibilities: an Expose imports all), ``expose X::**`` those
  members and, recursively, theirs; ``expose X`` exposes X and ``expose X::**`` X and all its descendants.
  Inherited members are not exposed (deviation: the standard would include them, which drags in library features
  such as ``subactions`` or ``start``). The view itself and what it owns are never members.
* Filters of the view and of the view definitions it is typed by (and their generals) all apply (conjunction).
* A filter is supported when it is built from classification tests ``@T`` against a metaclass of the SysML or
  KerML metamodel library packages (``@SysML::ActionUsage``) with ``and``/``&``, ``or``/``|``, ``not`` and
  parentheses. An element passes ``@T`` when its metaclass is T or specializes it in the library
  (``StateUsage specializes ActionUsage``). Any other filter is not applied; it is reported.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from .model import Diagnostic, Element, Ref, Relationship
from .resolution import Resolver

VIEW_USAGE_KINDS = {"ViewUsage"}
VIEW_DEFINITION_KIND = "ViewDefinition"
METAMODEL_PACKAGES = ("SysML", "KerML")

_TOKEN = re.compile(r"\s*(?:(?P<op>\(|\)|@|&|\|)|(?P<qn>(?:'(?:[^'\\]|\\.)*'|[A-Za-z_]\w*)"
                    r"(?:\s*::\s*(?:'(?:[^'\\]|\\.)*'|[A-Za-z_]\w*))*))")
_SEGMENT = re.compile(r"'(?:[^'\\]|\\.)*'|[A-Za-z_]\w*")


class UnsupportedFilter(Exception):
    pass


def _tokens(text: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if m is None or m.end() == pos:
            raise UnsupportedFilter(f"unsupported syntax at '{text[pos:pos + 20].strip()}'")
        if m.group("op"):
            out.append(("op", m.group("op")))
        else:
            word = m.group("qn")
            if word in ("and", "or", "not"):
                out.append(("op", {"and": "&", "or": "|"}.get(word, word)))
            else:
                out.append(("qn", word))
        pos = m.end()
    return out


def _segments(qn: str) -> list[str]:
    return [s[1:-1] if s.startswith("'") else s for s in _SEGMENT.findall(qn)]


def parse_filter(text: str) -> tuple:
    """Parse the supported filter subset into a tree: ("is", [segments]) | ("not", t) | ("and"/"or", a, b)."""
    toks = _tokens(text)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else (None, None)

    def take(kind, value=None):
        nonlocal pos
        k, v = peek()
        if k != kind or (value is not None and v != value):
            raise UnsupportedFilter(f"expected {value or kind} in '{text}'")
        pos += 1
        return v

    def disjunction():
        left = conjunction()
        while peek() == ("op", "|"):
            take("op", "|")
            left = ("or", left, conjunction())
        return left

    def conjunction():
        left = unary()
        while peek() == ("op", "&"):
            take("op", "&")
            left = ("and", left, unary())
        return left

    def unary():
        k, v = peek()
        if (k, v) == ("op", "not"):
            take("op", "not")
            return ("not", unary())
        if (k, v) == ("op", "("):
            take("op", "(")
            inner = disjunction()
            take("op", ")")
            return inner
        if (k, v) == ("op", "@"):
            take("op", "@")
            return ("is", _segments(take("qn")))
        raise UnsupportedFilter(f"only classification tests '@Metaclass' combined with and/or/not are evaluated: '{text}'")

    tree = disjunction()
    if pos != len(toks):
        raise UnsupportedFilter(f"unexpected '{toks[pos][1]}' in '{text}'")
    return tree


class ViewEvaluator:
    def __init__(self, elements: list[Element], resolver: Resolver):
        self.elements = elements
        self.resolver = resolver
        self.diagnostics: list[Diagnostic] = []
        self._metaclass_cache: dict[str, Optional[Element]] = {}
        self._closure_cache: dict[int, set[int]] = {}

    # ------------------------------------------------------------ metaclasses
    def metaclass(self, kind: str) -> Optional[Element]:
        """The library metaclass of an element kind (SysML::PartUsage, KerML::Feature), if the library has it."""
        if kind not in self._metaclass_cache:
            found = None
            for pkg in METAMODEL_PACKAGES:
                st, path, _c, _m = self.resolver.resolve_ref(Ref(f"{pkg}::{kind}", [[pkg, kind]]), None, None, "")
                if st == "resolved":
                    found = path[-1]
                    break
            self._metaclass_cache[kind] = found
        return self._metaclass_cache[kind]

    def closure(self, el: Element) -> set[int]:
        """ids (Python) of el and all its explicit generals, transitively."""
        key = id(el)
        if key not in self._closure_cache:
            seen: dict[int, Element] = {}
            todo = [el]
            while todo:
                e = todo.pop()
                if id(e) in seen:
                    continue
                seen[id(e)] = e
                todo.extend(self.resolver.generals(e))
            self._closure_cache[key] = set(seen)
        return self._closure_cache[key]

    def compile(self, tree, scope: Element, file: str) -> Callable[[Element], bool]:
        op = tree[0]
        if op == "is":
            segs = tree[1]
            st, path, _c, msg = self.resolver.resolve_ref(Ref("::".join(segs), [segs]), scope, None, file)
            if st != "resolved":
                raise UnsupportedFilter(f"'{'::'.join(segs)}' does not resolve: {msg}")
            target = path[-1]
            if target.origin != "library" or _root(target).qualified_name not in METAMODEL_PACKAGES:
                raise UnsupportedFilter(f"'@{'::'.join(segs)}' is not a SysML/KerML metaclass (only metaclass "
                                        "classification tests are evaluated)")

            def is_a(el: Element, target=target) -> bool:
                mc = self.metaclass(el.kind)
                return mc is not None and id(target) in self.closure(mc)
            return is_a
        if op == "not":
            inner = self.compile(tree[1], scope, file)
            return lambda el: not inner(el)
        left, right = self.compile(tree[1], scope, file), self.compile(tree[2], scope, file)
        if op == "and":
            return lambda el: left(el) and right(el)
        return lambda el: left(el) or right(el)

    # ------------------------------------------------------------------ views
    def view_definitions(self, view: Element) -> list[Element]:
        """View definitions the view is typed by, with their generals (their filters apply to the view)."""
        out: list[Element] = []
        for r in view.relationships:
            if r.source is view and r.type == "FeatureTyping" and r.target is not None:
                for e in [r.target, *self._generals_deep(r.target)]:
                    if e.kind == VIEW_DEFINITION_KIND and e not in out:
                        out.append(e)
        return out

    def _generals_deep(self, el: Element) -> list[Element]:
        out, todo = [], list(self.resolver.generals(el))
        while todo:
            e = todo.pop()
            if e not in out:
                out.append(e)
                todo.extend(self.resolver.generals(e))
        return out

    def exposed(self, view: Element) -> tuple[list[Relationship], list[Element]]:
        rels = [r for r in view.relationships if r.type == "Expose" and r.source is view]
        own = set(map(id, [view, *_descendants(view)]))
        members: list[Element] = []
        seen: set[int] = set()
        for r in rels:
            x = r.target
            if r.status != "resolved" or x is None:
                continue
            recursive = bool(r.attributes.get("recursive"))
            if r.attributes.get("importKind") == "namespace":
                found = _descendants(x) if recursive else list(x.owned)
            else:
                found = [x, *(_descendants(x) if recursive else [])]
            for e in found:
                if id(e) in seen or id(e) in own:
                    continue
                seen.add(id(e))
                members.append(e)
        return rels, members

    def rendering(self, view: Element) -> Optional[str]:
        for e in view.owned:
            if e.kind == "RenderingUsage" and e.keyword == "render":
                ref = next((r for r in e.relationships if r.source is e and r.type in ("ReferenceSubsetting", "FeatureTyping")), None)
                if ref is None:
                    return e.name
                return ref.target.qualified_name if ref.target is not None else ref.target_ref.text
        return None

    def evaluate(self, view: Element) -> None:
        rels, members = self.exposed(view)
        filters_out = []
        predicates = []
        for holder in [view, *self.view_definitions(view)]:
            for f in holder.details.get("filters", []):
                rec = {"text": f["text"], "declaredIn": holder.id, "supported": True}
                file = holder.location.file
                try:
                    predicates.append(self.compile(parse_filter(f["text"]), holder, file))
                except UnsupportedFilter as exc:
                    rec["supported"] = False
                    rec["reason"] = str(exc)
                    if holder.origin == "model":
                        self.diagnostics.append(Diagnostic(
                            "info", "UNSUPPORTED_DETAIL",
                            f"View filter is not applied ({exc}); the view shows what it exposes unfiltered by it",
                            file, f.get("line"), f.get("column"), holder, None, "extraction"))
                filters_out.append(rec)
        shown = [m for m in members if all(p(m) for p in predicates)]
        view.details["view"] = {
            "rendering": self.rendering(view),
            "exposes": [r.id for r in rels],
            "filters": filters_out,
            "members": [m.id for m in shown],
        }

    def run(self) -> None:
        for el in self.elements:
            if el.kind in VIEW_USAGE_KINDS and el.origin == "model":
                self.evaluate(el)


def _root(el: Element) -> Element:
    while el.owner is not None:
        el = el.owner
    return el


def _descendants(el: Element) -> list[Element]:
    out = []
    for m in el.owned:
        out.append(m)
        out.extend(_descendants(m))
    return out


def evaluate_views(elements: list[Element], resolver: Resolver) -> list[Diagnostic]:
    ev = ViewEvaluator(elements, resolver)
    ev.run()
    return ev.diagnostics
