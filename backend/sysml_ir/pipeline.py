"""End-to-end pipeline: discover -> parse -> extract -> resolve -> IR (JSON-ready dict)."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from . import SCHEMA_VERSION, __version__
from .catalog import link_catalog
from .config import ViewerConfig
from .extractor import extract
from .model import Diagnostic, Element, Relationship
from .resolution import STATUS_ORDER, Resolver, load_implicit_generalizations
from .stdlib import load_standard_library
from .validator_adapter import SysMLv2ParserAdapter
from .views import evaluate_views


def discover(model_dir: Path, suffixes=(".sysml",), exclude_dirs=()) -> list[Path]:
    if not model_dir.is_dir():
        return []
    out = []
    for p in model_dir.rglob("*"):
        if p.is_file() and p.suffix in suffixes and not any(part in exclude_dirs for part in p.relative_to(model_dir).parts):
            out.append(p)
    return sorted(out, key=lambda p: p.relative_to(model_dir).as_posix())


def _escape(name: str) -> str:
    return name if name.isidentifier() else "'" + name.replace("'", "\\'") + "'"


def assign_ids(elements: list[Element], diagnostics: list[Diagnostic],
               used: Optional[dict[str, Element]] = None) -> dict[str, Element]:
    """Deterministic IDs: qualified names; anonymous elements get owner-relative ordinals.

    Model elements are numbered first, so their IDs never depend on the library."""
    used = {} if used is None else used
    anon_counter: Counter = Counter()
    for el in elements:  # document order, files in sorted order
        owner_id = el.owner.id if el.owner is not None else None
        if el.name:
            qn = (el.owner.qualified_name + "::" if el.owner is not None and el.owner.qualified_name else
                  (owner_id + "::" if owner_id else "")) + _escape(el.name)
            el.qualified_name = qn if (el.owner is None or el.owner.qualified_name) else None
            base = qn
        else:
            scope = owner_id or el.location.file
            anon_counter[(scope, el.kind)] += 1
            base = f"{scope}::@{el.kind}[{anon_counter[(scope, el.kind)]}]"
        cand = base
        n = 1
        while cand in used:
            n += 1
            cand = f"{base}#{n}"
        if cand != base and el.name:
            other = used[base]
            diagnostics.append(Diagnostic(
                "warning", "DUPLICATE_NAME",
                f"'{el.name}' is declared more than once in the same namespace (also at "
                f"{other.location.file}:{other.location.line}); assigned id '{cand}'",
                el.location.file, el.location.line, el.location.column, el, None, "extraction"))
        el.id = cand
        used[cand] = el
    return used


def assign_relationship_ids(relationships: list[Relationship]) -> None:
    used: Counter = Counter()
    for r in relationships:
        owner = r.owner.id if r.owner is not None else r.location.file
        src = r.source.id if r.source is not None and r.source_ref is None else (r.source_ref.text if r.source_ref else "")
        tgt = r.target.id if r.target is not None and r.target_ref is None else (r.target_ref.text if r.target_ref else "")
        base = f"{r.type}:{owner}:{src}->{tgt}" if src and src != owner else f"{r.type}:{owner}->{tgt}"
        used[base] += 1
        r.id = base if used[base] == 1 else f"{base}#{used[base]}"


def _element_json(el: Element, resolver: Resolver) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": el.id,
        "name": el.name,
        "qualifiedName": el.qualified_name,
        "kind": el.kind,
        "category": el.category,
        "owner": el.owner.id if el.owner is not None else None,
        "ownedElements": [m.id for m in el.owned],
        "location": el.location.to_json(),
    }
    if el.short_name:
        out["shortName"] = el.short_name
    if el.keyword:
        out["keyword"] = el.keyword
    if el.modifiers:
        out["modifiers"] = dict(sorted(el.modifiers.items()))
    if el.multiplicity:
        out["multiplicity"] = el.multiplicity
    if el.value:
        out["value"] = el.value
    if el.documentation:
        out["documentation"] = el.documentation
    if el.comments:
        out["comments"] = el.comments
    if el.details:
        out["details"] = el.details
    if el.in_error_region:
        out["inErrorRegion"] = True
    # owning package
    node = el.owner
    while node is not None and node.category != "package":
        node = node.owner
    out["owningPackage"] = node.id if node is not None else None
    out["relationships"] = [r.id for r in el.relationships]

    own_rels = [r for r in el.relationships if r.source is el or r.owner is el]
    statuses = [r.status for r in own_rels]
    out["resolution"] = max(statuses, key=STATUS_ORDER.index) if statuses else "n/a"

    derived: dict[str, Any] = {}
    if el.category in ("definition", "usage"):
        typings = [r.target.id for r in el.relationships if r.type == "FeatureTyping" and r.source is el and r.target]
        if typings:
            derived["typedBy"] = typings
        if el.category == "usage":
            eff_types = [t.id for t in resolver.effective_types(el)]
            if eff_types:
                derived["effectiveTypes"] = eff_types
        generals = [g.id for g in resolver.generals(el)]
        if generals:
            derived["generals"] = generals
        feats = resolver.effective_features(el)
        if feats:
            derived["effectiveFeatures"] = [
                {"id": f.id, **({"inheritedFrom": src.id} if src is not None else {})} for f, src in feats
            ]
    if derived:
        out["derived"] = derived
    return out


def _relationship_json(r: Relationship) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": r.id,
        "type": r.type,
        "source": r.source.id if r.source is not None else None,
        "target": r.target.id if r.target is not None else None,
        "owner": r.owner.id if r.owner is not None else None,
        "status": r.status,
        "location": r.location.to_json(),
    }
    if r.source_ref is not None:
        out["sourceRef"] = r.source_ref.to_json()
        out["sourceStatus"] = r.source_status
    if r.target_ref is not None:
        out["targetRef"] = r.target_ref.to_json()
        out["targetStatus"] = r.target_status
    if r.source_path and (len(r.source_path) > 1 or r.source_ref and r.source_ref.is_chain):
        out["sourcePath"] = [e.id for e in r.source_path]
    if r.target_path and (len(r.target_path) > 1 or r.target_ref and r.target_ref.is_chain):
        out["targetPath"] = [e.id for e in r.target_path]
    if r.message:
        out["message"] = r.message
    if r.candidates:
        out["candidates"] = sorted({c.id for c in r.candidates})
    if r.attributes:
        out["attributes"] = r.attributes
    return out


def _library_elements_json(relationships: list[Relationship], resolver: Resolver) -> list[dict[str, Any]]:
    """Library elements referenced by the model, plus their owners and general types (not the whole library)."""
    seen: dict[str, Element] = {}

    def add(el: Optional[Element]):
        while el is not None and el.origin == "library" and el.id not in seen:
            seen[el.id] = el
            for g in resolver.generals(el):
                add(g)
            el = el.owner

    for r in relationships:
        for el in [r.source, r.target, *r.source_path, *r.target_path, *r.candidates]:
            if el is not None:
                add(el)
    out = []
    for el in sorted(seen.values(), key=lambda e: e.id):
        rec: dict[str, Any] = {
            "id": el.id, "name": el.name, "qualifiedName": el.qualified_name, "kind": el.kind,
            "category": el.category, "keyword": el.keyword, "owner": el.owner.id if el.owner else None,
            "origin": "library", "location": el.location.to_json(),
        }
        if el.short_name:
            rec["shortName"] = el.short_name
        if el.modifiers:
            rec["modifiers"] = dict(sorted(el.modifiers.items()))
        if el.documentation:
            rec["documentation"] = el.documentation[:1]
        generals = [g.id for g in resolver.generals(el)]
        if generals:
            rec["generals"] = generals
        out.append(rec)
    return out


def build_ir(config: ViewerConfig, adapter: Optional[SysMLv2ParserAdapter] = None,
             library_diagnostics: Optional[list] = None) -> dict[str, Any]:
    """``library_diagnostics``, if given, receives the extraction diagnostics of the library files (not in the IR)."""
    adapter = adapter or SysMLv2ParserAdapter(config.validator_path, search_from=config.base_dir)
    model_dir = config.model_dir
    diagnostics: list[Diagnostic] = []
    files = discover(model_dir, config.include_suffixes, config.exclude_dirs)
    if not model_dir.is_dir():
        diagnostics.append(Diagnostic("error", "MODEL_DIR_NOT_FOUND", f"Model directory not found: {model_dir.name}",
                                      stage="discovery"))
    elif not files:
        diagnostics.append(Diagnostic("warning", "NO_MODEL_FILES", "No .sysml files found in the model directory",
                                      stage="discovery"))

    elements: list[Element] = []
    relationships: list[Relationship] = []
    roots_by_file: dict[str, list[Element]] = {}
    file_records = []
    for path in files:
        rel_path = path.relative_to(model_dir).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            diagnostics.append(Diagnostic("error", "FILE_READ_ERROR", f"Cannot read file: {exc}", rel_path,
                                          stage="discovery"))
            file_records.append({"path": rel_path, "status": "unreadable"})
            continue
        result = adapter.parse_text(text)
        for err in result.errors:
            diagnostics.append(Diagnostic("error", "PARSE_ERROR", err.message, rel_path, err.line, err.column,
                                          stage="parse"))
        ex = extract(result, rel_path, adapter.listener_cls)
        elements.extend(ex.elements)
        relationships.extend(ex.relationships)
        diagnostics.extend(ex.diagnostics)
        roots_by_file[rel_path] = ex.roots
        file_records.append({
            "path": rel_path,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "lines": text.count("\n") + (0 if text.endswith("\n") or not text else 1),
            "status": "parsed" if result.ok else "parsed-with-errors",
            "syntaxErrors": len(result.errors),
            "rootElements": ex.roots,
        })

    used_ids = assign_ids(elements, diagnostics)
    assign_relationship_ids(relationships)

    # external dependency: the SysML v2 standard library (never part of the model's elements)
    library = load_standard_library(config.standard_library, adapter)
    if library_diagnostics is not None:
        library_diagnostics.extend(library.extraction_diagnostics)
    # Duplicate names inside the library would come from scopes this extractor does not model (the 2026-08
    # library has none); they are counted in the library info, not reported as model issues.
    library_notes: list[Diagnostic] = []
    assign_ids(library.elements, library_notes, used_ids)
    if library_notes:
        library.info["extractionNotes"] = {
            "duplicateNames": len(library_notes),
            "explanation": "Same-named elements in one namespace as extracted by this extractor (a scope it does "
                           "not model); IDs are disambiguated with '#n'.",
        }
    assign_relationship_ids(library.relationships)
    diagnostics.extend(library.diagnostics)
    for el in elements:
        if el.in_error_region:
            diagnostics.append(Diagnostic(
                "warning", "ELEMENT_IN_ERROR_REGION",
                f"{el.id} was extracted from a region with syntax errors; its content may be incomplete",
                el.location.file, el.location.line, el.location.column, el, None, "extraction"))

    resolver = Resolver(elements + library.elements, relationships + library.relationships,
                        {**roots_by_file, **library.roots_by_file}, library_loaded=library.loaded,
                        implicit_generalizations=load_implicit_generalizations(library.info.get("release")))
    resolver.resolve_all(relationships)  # library relationships are resolved on demand
    resolver.shadowing_diagnostics()
    for el in elements:
        if el.details.get("nameSource") != "redefinition":
            continue
        redef = next(r for r in el.relationships if r.type == "Redefinition" and r.source is el)
        if redef.target is not None and redef.target.name != el.name:
            diagnostics.append(Diagnostic(
                "warning", "IMPLICIT_NAME_MISMATCH",
                f"{el.id} takes its name from the reference '{redef.target_ref.text}', but the redefined "
                f"feature is named '{redef.target.name}' (alias or short name used)",
                el.location.file, el.location.line, el.location.column, el, None, "resolution"))
    diagnostics.extend(resolver.diagnostics)
    diagnostics.extend(evaluate_views(elements, resolver))

    catalog, cat_diags = link_catalog(config.requirements_catalog, config.base_dir, elements)
    diagnostics.extend(cat_diags)

    for rec in file_records:
        if "rootElements" in rec:
            rec["rootElements"] = [e.id for e in rec["rootElements"]]

    element_json = [_element_json(e, resolver) for e in elements]
    rel_json = [_relationship_json(r) for r in relationships]
    diagnostics.sort(key=lambda d: (0 if d.stage == "discovery" else 1, *d.sort_key()))

    system_roots = [e.id for e in elements
                    if e.kind == "PartUsage" and (e.owner is None or e.owner.category == "package")]
    library_json = _library_elements_json(relationships, resolver)
    status_counts = Counter(r.status for r in relationships)
    diag_counts = Counter(d.code for d in diagnostics)
    summary = {
        "filesDiscovered": len(files),
        "filesParsed": sum(1 for f in file_records if f.get("status") in ("parsed", "parsed-with-errors")),
        "filesParsedWithoutErrors": sum(1 for f in file_records if f.get("status") == "parsed"),
        "filesWithSyntaxErrors": sum(1 for f in file_records if f.get("status") == "parsed-with-errors"),
        "elements": len(elements),
        "elementsByKind": dict(sorted(Counter(e.kind for e in elements).items())),
        "relationships": len(relationships),
        "relationshipsByType": dict(sorted(Counter(r.type for r in relationships).items())),
        "relationshipsResolved": status_counts.get("resolved", 0),
        "relationshipsUnresolved": sum(status_counts.get(s, 0) for s in ("unresolved", "partial", "ambiguous", "library", "missing-import")),
        "relationshipsToLibrary": sum(1 for r in relationships if r.status == "resolved" and r.target is not None
                                      and r.target.origin == "library"),
        "relationshipsByStatus": dict(sorted(status_counts.items())),
        "parseErrors": diag_counts.get("PARSE_ERROR", 0),
        "semanticErrors": sum(1 for d in diagnostics if d.stage == "resolution" and d.severity == "error"),
        "semanticWarnings": sum(1 for d in diagnostics if d.stage == "resolution" and d.severity == "warning"),
        "unsupportedConstructs": diag_counts.get("UNSUPPORTED_CONSTRUCT", 0) + diag_counts.get("UNSUPPORTED_DETAIL", 0),
        "diagnosticsByCode": dict(sorted(diag_counts.items())),
        "systemRoots": system_roots,
        "library": {
            "status": library.info.get("status"),
            "release": library.info.get("release"),
            "files": library.info.get("files", 0),
            "elements": len(library.elements),
            "referencedElements": len(library_json),
        },
    }

    ir: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "generator": {"name": "sysmlv2_viewer/sysml_ir", "version": __version__, "parser": adapter.info()},
        "model": {"name": config.model_name, "rootDirectory": model_dir.name},
        "files": file_records,
        "elements": element_json,
        "relationships": rel_json,
        "diagnostics": [d.to_json() for d in diagnostics],
        "summary": summary,
        "libraries": [library.info],
        "libraryElements": library_json,
    }
    if catalog is not None:
        ir["requirementCatalog"] = catalog
    return ir
