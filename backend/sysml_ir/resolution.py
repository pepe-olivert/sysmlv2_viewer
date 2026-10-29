"""Cross-file name resolution for extracted SysML v2 elements.

This is a deliberately conservative subset of SysML v2 / KerML name resolution:

* All files share one global namespace containing every file's root elements.
* An unqualified name is looked up in the referencing namespace and then in
  each enclosing namespace, outward to the global namespace. At each level the
  candidates are, in order: owned members (by name or short name); otherwise
  inherited members (via subclassification / typing / subsetting /
  redefinition) together with imported members.
* Qualified names (``A::B``) and feature chains (``a.b``) are resolved segment
  by segment against owned, inherited and publicly imported members.
* Namespace imports (``X::*``), membership imports (``X::Y``) and recursive
  imports (``::**``) are honoured; private imports are not re-exported and
  private members are not importable.
* If more than one distinct element matches, the reference is reported as
  *ambiguous* and left unresolved. Nothing is guessed.
* The SysML v2 standard library, when loaded, contributes its root packages to
  the global namespace like any model file. Nothing is imported implicitly: an
  unqualified library name (``Real``) needs an import, a qualified one
  (``ScalarValues::Real``) does not.
* Implicit specialization (S1): every definition and usage implicitly
  specializes the default library type of its kind (``part def`` ->
  ``Parts::Part``, ``action`` -> ``Actions::actions``, ...; table in
  ``implicit_generalizations/<release>.json``, taken from the Pilot). A
  definition gets it unless an explicit general already reaches it; a usage
  only when it has no explicit specialization. A portion (``timeslice``,
  ``snapshot``) sees the features of the occurrence it is a portion of. These
  generals are used for *name lookup only* (inherited members such as
  ``start``, ``done``, ``shape``, ``boundingShapes``); they are not
  relationships and do not appear in the IR or the diagrams.
* Inherited members (S1): a feature redefined by an owned feature, or by
  another inherited candidate, is not an inherited member (KerML), so
  ``engine`` found both as ``Vehicle::engine`` and as its redefinition
  ``vehicle_b::engine`` resolves to the redefinition, not to an ambiguity.
  Unnamed ``perform x;`` / ``exhibit x;`` / ``include x;`` ... usages are
  found under their effective name ``x`` (``details.effectiveName``).
* Imports (S1): a membership import of an alias (``import ShapeItems::Box;``
  where ``Box`` is ``alias Box for RectangularCuboid``) makes the element
  visible under the alias name; ``import all`` ignores visibility; an import
  whose target is visible only through another import of the same namespace is
  resolved (imports are resolved to a fixpoint first).
* Connector end references are resolved in the namespace that owns the
  connector (the extractor sets their scope), as the Pilot does.
* A name that is not visible but is declared as a public member of some package
  (model or library) is reported as ``missing-import`` with those declarations
  as candidates. It is never resolved to them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

from .model import Diagnostic, Element, Ref, Relationship

GENERAL_TYPES_FOR_DEFINITION = ("Subclassification",)
GENERAL_TYPES_FOR_USAGE = ("FeatureTyping", "Subsetting", "ReferenceSubsetting", "Redefinition")

IMPLICIT_GENERALIZATIONS_DIR = Path(__file__).resolve().parent / "implicit_generalizations"


def load_implicit_generalizations(release: Optional[str]) -> dict[str, str]:
    """Element kind -> qualified name of its default library supertype for ``release`` ({} if not tabulated)."""
    path = IMPLICIT_GENERALIZATIONS_DIR / f"{release}.json"
    if not release or not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8"))["map"])


STATUS_ORDER = ["resolved", "library", "partial", "missing-import", "unresolved", "ambiguous"]


def worst(*statuses: Optional[str]) -> str:
    present = [s for s in statuses if s]
    return max(present, key=STATUS_ORDER.index) if present else "resolved"


class Resolver:
    def __init__(self, elements: list[Element], relationships: list[Relationship], roots_by_file: dict[str, list[Element]],
                 library_loaded: bool = False, implicit_generalizations: Optional[dict[str, str]] = None):
        self.elements = elements
        self.library_loaded = library_loaded
        # kind -> default supertype (qualified name); only meaningful with the standard library loaded
        self.implicit_generalizations = implicit_generalizations if library_loaded and implicit_generalizations else {}
        self._implicit_cache: dict[str, Optional[Element]] = {}
        self._package_members: Optional[dict[str, list[Element]]] = None
        self.relationships = relationships
        self.roots: list[Element] = [e for f in sorted(roots_by_file) for e in roots_by_file[f]]
        self.diagnostics: list[Diagnostic] = []
        self._in_progress: set[int] = set()
        self._done: set[int] = set()
        self._owned_index: dict[int, dict[str, list[Element]]] = {}
        self._root_index: dict[str, list[Element]] = {}
        for e in self.roots:
            for key in _names(e):
                self._root_index.setdefault(key, []).append(e)
        self._root_imports: dict[str, list[Relationship]] = {}
        for r in relationships:
            if r.type == "Import" and r.source is None:
                self._root_imports.setdefault(r.location.file, []).append(r)
        self._effective_cache: dict[int, list[tuple[Element, Optional[Element]]]] = {}

    # ------------------------------------------------------------ indexes
    def owned_named(self, ns: Element, name: str) -> list[Element]:
        idx = self._owned_index.get(id(ns))
        if idx is None:
            idx = {}
            for m in ns.owned:
                for key in _names(m):
                    idx.setdefault(key, []).append(m)
            self._owned_index[id(ns)] = idx
        return list(idx.get(name, []))

    def imports_of(self, ns: Element) -> list[Relationship]:
        return [r for r in ns.relationships if r.type == "Import" and r.source is ns]

    def general_rels(self, el: Element) -> list[Relationship]:
        types = GENERAL_TYPES_FOR_DEFINITION if el.category == "definition" else GENERAL_TYPES_FOR_USAGE
        if el.category not in ("definition", "usage"):
            return []
        return [r for r in el.relationships if r.source is el and r.type in types]

    def generals(self, el: Element) -> list[Element]:
        """Explicit generals (the targets of the element's own specialization relationships)."""
        out = []
        for r in self.general_rels(el):
            self.resolve(r)
            if r.target is not None and r.target is not el:
                out.append(r.target)
        return out

    def implicit_general(self, el: Element) -> Optional[Element]:
        """Default library supertype of a definition or usage (None if there is none to add).

        Only used for name lookup, never reported as a relationship. Following the Pilot, a definition gets its
        default supertype unless an explicit general already reaches it (``item def SpatialItem :> SpatialFrame``
        still inherits from ``Items::Item``, because ``SpatialFrame`` is a KerML structure). A usage gets its default
        (base) feature only when it has no explicit specialization at all: its explicit typing/subsetting/redefinition
        supplies the inherited members, and an unresolved explicit one stays unresolved instead of being bypassed."""
        qn = self.implicit_generalizations.get(el.kind)
        if qn is None or el.category not in ("definition", "usage"):
            return None
        if el.category == "usage" and self.general_rels(el):
            return None
        if qn not in self._implicit_cache:
            status, target, _c, _m = self.resolve_qn(qn.split("::"), None, None, "")
            self._implicit_cache[qn] = target if status == "resolved" else None
        target = self._implicit_cache[qn]
        if target is None or target is el:
            return None
        if el.category == "definition" and self.conforms(el, target):
            return None
        return target

    def conforms(self, el: Element, general: Element) -> bool:
        """True if ``general`` is reachable from ``el`` through explicit generals (or implicit ones of the generals)."""
        stack, seen = list(self.generals(el)), {id(el)}
        while stack:
            g = stack.pop()
            if g is general:
                return True
            if id(g) in seen:
                continue
            seen.add(id(g))
            stack.extend(self.lookup_generals(g))
        return False

    def lookup_generals(self, el: Element) -> list[Element]:
        """Generals used for inherited-member lookup.

        The explicit generals plus the implicit default supertype; for a portion usage (``timeslice``/``snapshot``)
        without explicit specialization, the occurrence it is a portion of (SysML: a portion has the types of the
        occurrence whose portion it is, so it sees that occurrence's features)."""
        out = list(self.generals(el))
        if el.category == "usage" and not out and el.modifiers.get("portionKind") and el.owner is not None \
                and el.owner.category in ("usage", "definition"):
            return [el.owner]
        implicit = self.implicit_general(el)
        if implicit is not None and implicit not in out:
            out.append(implicit)
        return out

    # ---------------------------------------------------- member lookup
    def follow_alias(self, els: Iterable[Element]) -> list[Element]:
        out = []
        for e in els:
            if e.kind == "Alias":
                rel = next((r for r in e.relationships if r.type == "Alias"), None)
                if rel is not None:
                    self.resolve(rel)
                    if rel.target is not None:
                        out.append(rel.target)
                        continue
            out.append(e)
        return out

    def inherited_named(self, el: Element, name: str, seen: Optional[set] = None) -> list[Element]:
        seen = seen if seen is not None else set()
        if id(el) in seen:
            return []
        seen.add(id(el))
        out: list[Element] = []
        for g in self.lookup_generals(el):
            owned = [m for m in self.owned_named(g, name) if m.modifiers.get("visibility") != "private"]
            out.extend(self.follow_alias(owned) if owned else self.inherited_named(g, name, seen))
        # a feature redefined by an owned feature of el is not an inherited member of el (KerML inheritedMemberships)
        redefined = self.redefined_by_owned(el, resolve=True) if out else set()
        return self.without_redefined([c for c in _dedupe(out) if id(c) not in redefined])

    def redefines(self, feature: Element, other: Element, seen: Optional[set] = None) -> bool:
        """True if ``feature`` redefines ``other`` directly or through a chain of redefinitions."""
        seen = seen if seen is not None else set()
        if id(feature) in seen:
            return False
        seen.add(id(feature))
        for r in feature.relationships:
            if r.type == "Redefinition" and r.source is feature:
                self.resolve(r)
                if r.target is other or (r.target is not None and self.redefines(r.target, other, seen)):
                    return True
        return False

    def without_redefined(self, cands: list[Element]) -> list[Element]:
        """Drop inherited candidates that another candidate redefines (a redefined feature is not inherited)."""
        if len(cands) < 2:
            return cands
        return [c for c in cands if not any(o is not c and self.redefines(o, c) for o in cands)]

    def imported_named(self, ns: Optional[Element], name: str, public_only: bool, seen: Optional[set] = None,
                       file: Optional[str] = None) -> list[Element]:
        seen = seen if seen is not None else set()
        key = (id(ns), file)
        if key in seen:
            return []
        seen.add(key)
        imports = self.imports_of(ns) if ns is not None else self._root_imports.get(file or "", [])
        out: list[Element] = []
        for imp in imports:
            vis = imp.attributes.get("visibility", "public")
            if public_only and vis != "public":
                continue
            if id(imp) in self._in_progress:
                continue
            self.resolve(imp)
            target = imp.target
            if target is None:
                continue
            # 'import all' imports memberships regardless of their declared visibility (KerML isImportAll)
            every = bool(imp.attributes.get("importAll"))
            if imp.attributes.get("importKind") == "namespace":
                out.extend(self.exported_named(target, name, seen, every))
                if imp.attributes.get("recursive"):
                    for nested in _descendant_namespaces(target):
                        out.extend(self.exported_named(nested, name, seen, every))
            else:
                # a membership import makes the member visible under the name of the imported membership: for an
                # alias ('import ShapeItems::Box;', 'alias Box for RectangularCuboid') that is the alias name, while
                # imp.target is the aliased element
                last = imp.target_ref.chain[-1][-1] if imp.target_ref is not None and imp.target_ref.chain else None
                if name in _names(target) or name == last:
                    out.append(target)
                if imp.attributes.get("recursive"):
                    for nested in [target, *_descendant_namespaces(target)]:
                        out.extend(self.exported_named(nested, name, seen))
        return _dedupe(self.follow_alias(out))

    def exported_named(self, ns: Element, name: str, seen: Optional[set] = None, every: bool = False) -> list[Element]:
        """Members of ``ns`` visible from outside it (public owned, inherited, public imports); with ``every``
        ('import all') owned members of any visibility."""
        owned = [m for m in self.owned_named(ns, name)
                 if every or m.modifiers.get("visibility") not in ("private", "protected")]
        if owned:
            return self.follow_alias(owned)
        return _dedupe(self.inherited_named(ns, name) + self.imported_named(ns, name, not every, seen))

    def visible_named(self, ns: Element, name: str, exclude: Optional[Element]) -> list[Element]:
        owned = [m for m in self.owned_named(ns, name) if m is not exclude]
        if owned:
            return self.follow_alias(owned)
        inherited = [m for m in self.inherited_named(ns, name) if m is not exclude]
        imported = [m for m in self.imported_named(ns, name, False) if m is not exclude]
        return _dedupe(inherited + imported)

    def member_named(self, el: Element, name: str) -> list[Element]:
        """Lookup used for qualification segments and feature chains."""
        owned = self.owned_named(el, name)
        if owned:
            return self.follow_alias(owned)
        return _dedupe(self.inherited_named(el, name) + self.imported_named(el, name, True))

    # ---------------------------------------------------- reference resolution
    def resolve_ref(self, ref: Ref, scope: Optional[Element], exclude: Optional[Element], file: str):
        """Return (status, path, candidates, message)."""
        if not ref.chain or not ref.chain[0]:
            return "unresolved", [], [], f"Empty reference '{ref.text}'"
        path: list[Element] = []
        first_qn = ref.chain[0]
        status, el, cands, msg = self.resolve_qn(first_qn, None if ref.global_scope else scope, exclude, file)
        if el is None:
            return status, path, cands, msg
        path.append(el)
        for seg in ref.chain[1:]:
            current = el
            for i, name in enumerate(seg):
                found = self.member_named(current, name)
                if len(found) > 1:
                    return "ambiguous", path, found, (
                        f"'{name}' in feature chain '{ref.text}' is ambiguous in {current.id}")
                if not found:
                    return "partial", path, [], (
                        f"'{name}' in feature chain '{ref.text}' is not a feature of {current.id}"
                        + (" (it has no resolved type)" if not self.lookup_generals(current) and current.category == "usage" else ""))
                current = found[0]
            el = current
            path.append(el)
        return "resolved", path, [], None

    def resolve_qn(self, segs: list[str], scope: Optional[Element], exclude: Optional[Element], file: str):
        first = segs[0]
        ns = scope
        cands: list[Element] = []
        while True:
            if ns is None:
                cands = [e for e in self._root_index.get(first, []) if e is not exclude]
                if not cands:
                    cands = [e for e in self.imported_named(None, first, False, file=file) if e is not exclude]
                break
            cands = self.visible_named(ns, first, exclude)
            if cands:
                break
            ns = ns.owner
        if len(cands) > 1:
            return "ambiguous", None, cands, f"'{first}' is ambiguous: " + ", ".join(c.id for c in cands)
        if not cands:
            return self._unresolved(segs)
        el = cands[0]
        for name in segs[1:]:
            found = self.member_named(el, name)
            if len(found) > 1:
                return "ambiguous", None, found, f"'{name}' is ambiguous in {el.id}: " + ", ".join(c.id for c in found)
            if not found:
                return "unresolved", None, [], f"'{name}' is not a member of {el.id}"
            el = found[0]
        return "resolved", el, [], None

    def package_members_named(self, name: str) -> list[Element]:
        """Public elements owned directly by a package (model or library) with this name or short name."""
        if self._package_members is None:
            idx: dict[str, list[Element]] = {}
            for e in self.elements:
                if e.owner is not None and e.owner.category == "package" and e.modifiers.get("visibility") not in ("private", "protected"):
                    for key in _names(e):
                        idx.setdefault(key, []).append(e)
            self._package_members = idx
        return self._package_members.get(name, [])

    def _unresolved(self, segs: list[str]):
        qn = "::".join(segs)
        candidates = self.package_members_named(segs[0])
        if candidates:
            where = ", ".join(f"{c.id} ({'standard library' if c.origin == 'library' else 'model'}: {c.location.file})"
                              for c in candidates[:4])
            more = f" and {len(candidates) - 4} more" if len(candidates) > 4 else ""
            example = candidates[0]
            hint = f"'private import {example.owner.qualified_name}::{example.name};'" if example.owner.qualified_name else "an import"
            return "missing-import", None, candidates, (
                f"'{segs[0]}' is not visible here: no owned, inherited or imported member has this name. "
                f"It is declared as {where}{more}; the enclosing package needs an import such as {hint}")
        note = "" if self.library_loaded else " (the SysML v2 standard library is not loaded, so library names cannot be resolved)"
        return "unresolved", None, [], f"Cannot resolve '{qn}' in this scope or any enclosing/imported namespace{note}"

    def resolve(self, rel: Relationship) -> None:
        if id(rel) in self._done or id(rel) in self._in_progress:
            return
        self._in_progress.add(id(rel))
        try:
            file = rel.location.file
            msgs = []
            if rel.source_ref is not None:
                st, path, cands, msg = self.resolve_ref(rel.source_ref, rel.scope, rel.exclude_self, file)
                rel.source_status = st
                rel.source_path = path
                if st == "resolved":
                    rel.source = path[-1]
                if cands:
                    rel.candidates.extend(cands)
                if msg:
                    msgs.append(f"source: {msg}")
            elif rel.source is not None:
                rel.source_status = "resolved"
            if rel.target_ref is not None:
                st, path, cands, msg = self.resolve_ref(rel.target_ref, rel.scope, rel.exclude_self, file)
                rel.target_status = st
                rel.target_path = path
                if st == "resolved":
                    rel.target = path[-1]
                if cands:
                    rel.candidates.extend(cands)
                if msg:
                    msgs.append(f"target: {msg}" if rel.source_ref is not None else msg)
            elif rel.target is not None:
                rel.target_status = "resolved"
            else:
                rel.target_status = "unresolved"
                msgs.append("relationship has no target")
            rel.status = worst(rel.source_status, rel.target_status)
            rel.message = "; ".join(msgs) or None
        finally:
            self._in_progress.discard(id(rel))
            self._done.add(id(rel))

    def _reset(self, rel: Relationship) -> None:
        """Forget a resolution result so that ``resolve`` computes it again."""
        self._done.discard(id(rel))
        if rel.source_ref is not None:
            rel.source = None
        if rel.target_ref is not None:
            rel.target = None
        rel.status, rel.source_status, rel.target_status, rel.message = "pending", None, None, None
        rel.candidates, rel.source_path, rel.target_path = [], [], []

    def _stabilize_imports(self, rels: list[Relationship]) -> None:
        """Resolve imports until the import graph no longer changes.

        An import target may be visible only through another import of the same namespace
        (``import RiskMetadata::*; import RiskLevelEnum::*;``). Resolving one import can trigger the other while the
        first is still in progress, which then fails for that reason alone. Failed imports are therefore retried
        once every import has been attempted; if a retry succeeds, every result computed against the incomplete
        import graph is discarded and recomputed. Imports that still fail are genuine failures."""
        imports = [r for r in rels if r.type == "Import"]
        for _ in range(len(imports) + 1):
            for r in imports:
                self.resolve(r)
            failed = [r for r in imports if r.status != "resolved"]
            if not failed:
                return
            for r in failed:
                self._reset(r)
            for r in failed:
                self.resolve(r)
            if all(r.status != "resolved" for r in failed):
                return
            for rel in self.relationships:
                if rel.type != "Import" or rel.status != "resolved":
                    self._reset(rel)

    def resolve_all(self, relationships: Optional[list[Relationship]] = None) -> None:
        """Resolve (and report on) the given relationships; library relationships are resolved on demand."""
        rels = self.relationships if relationships is None else relationships
        self._stabilize_imports(rels)
        for rel in rels:
            self.resolve(rel)
        for rel in rels:
            if rel.status == "resolved":
                continue
            sev = {"partial": "warning", "missing-import": "error", "unresolved": "error", "ambiguous": "error"}[rel.status]
            code = {"partial": "PARTIALLY_RESOLVED_REFERENCE", "missing-import": "MISSING_IMPORT",
                    "unresolved": "UNRESOLVED_REFERENCE", "ambiguous": "AMBIGUOUS_REFERENCE"}[rel.status]
            self.diagnostics.append(Diagnostic(
                sev, code, f"{rel.type}: {rel.message}", rel.location.file, rel.location.line,
                rel.location.column, rel.owner, rel, "resolution"))

    # ------------------------------------------------------- derived data
    def redefined_by_owned(self, el: Element, resolve: bool = False) -> set[int]:
        """Features redefined (directly or transitively) by the owned features of ``el``. With ``resolve`` the
        redefinitions are resolved first (lookup must not depend on resolution order); a redefinition that is
        being resolved right now contributes nothing."""
        out: set[int] = set()
        stack = [m for m in el.owned]
        visited: set[int] = set()
        while stack:
            m = stack.pop()
            if id(m) in visited:
                continue
            visited.add(id(m))
            for r in m.relationships:
                if resolve and r.type == "Redefinition" and r.source is m:
                    self.resolve(r)
                if r.type == "Redefinition" and r.source is m and r.target is not None:
                    out.add(id(r.target))
                    stack.append(r.target)
        return out

    def effective_features(self, el: Element, seen: Optional[set] = None) -> list[tuple[Element, Optional[Element]]]:
        """Owned features plus inherited ones that are neither redefined nor hidden by name.

        Returns (feature, inheritedFromGeneral) pairs; the general is None for owned features.
        """
        if id(el) in self._effective_cache:
            return self._effective_cache[id(el)]
        seen = seen if seen is not None else set()
        if id(el) in seen:
            return []
        seen = seen | {id(el)}
        owned = [m for m in el.owned if m.category == "usage"]
        result: list[tuple[Element, Optional[Element]]] = [(m, None) for m in owned]
        redefined = self.redefined_by_owned(el)
        owned_names = {m.name for m in owned if m.name}
        present = {id(m) for m in owned}
        for g in self.generals(el):
            if g.origin == "library" and el.origin != "library":
                # Features inherited from library types (e.g. Base::DataValue::self) are not shown in
                # model diagrams; the library type itself is still recorded as a general.
                continue
            for feat, _src in self.effective_features(g, seen):
                if id(feat) in present or id(feat) in redefined:
                    continue
                if feat.name and feat.name in owned_names:
                    continue  # hidden by an owned feature of the same name (reported separately)
                if feat.modifiers.get("visibility") == "private":
                    continue
                present.add(id(feat))
                result.append((feat, _src or g))
        self._effective_cache[id(el)] = result
        return result

    def effective_types(self, el: Element, seen: Optional[set] = None) -> list[Element]:
        """Definitions that type a usage directly or through subsetting/redefinition."""
        seen = seen if seen is not None else set()
        if id(el) in seen or el.category != "usage":
            return []
        seen.add(id(el))
        out: list[Element] = []
        for r in self.general_rels(el):
            self.resolve(r)
            if r.target is None:
                continue
            if r.type == "FeatureTyping":
                out.append(r.target)
            else:
                out.extend(self.effective_types(r.target, seen))
        return _dedupe(out)

    def shadowing_diagnostics(self) -> None:
        for el in self.elements:
            if el.category not in ("definition", "usage") or el.origin != "model":
                continue
            redefined = self.redefined_by_owned(el)
            for g in self.generals(el):
                inherited = {f.name: f for f, _ in self.effective_features(g) if f.name and id(f) not in redefined}
                for m in el.owned:
                    if m.category != "usage" or not m.name or m.name not in inherited:
                        continue
                    if any(r.type == "Redefinition" and r.source is m for r in m.relationships):
                        continue
                    other = inherited[m.name]
                    self.diagnostics.append(Diagnostic(
                        "warning", "NAME_HIDES_INHERITED_FEATURE",
                        f"'{m.name}' in {el.id} has the same name as inherited feature {other.id} but does not "
                        f"redefine it (SysML v2 would treat it as a distinct feature; use ':>>' / 'redefines' "
                        f"if a redefinition is intended)",
                        m.location.file, m.location.line, m.location.column, m, None, "resolution"))


def _names(e: Element) -> list[str]:
    out = []
    if e.name:
        out.append(e.name)
    if e.short_name and e.short_name != e.name:
        out.append(e.short_name)
    effective = e.details.get("effectiveName") if not out else None  # 'perform x;' is named x (extractor)
    if effective:
        out.append(effective)
    return out


def _dedupe(els: Iterable[Element]) -> list[Element]:
    seen: set[int] = set()
    out = []
    for e in els:
        if id(e) not in seen:
            seen.add(id(e))
            out.append(e)
    return out


def _descendant_namespaces(el: Element) -> list[Element]:
    out = []
    for m in el.owned:
        out.append(m)
        out.extend(_descendant_namespaces(m))
    return out
