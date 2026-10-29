"""Optional linking of an external requirement catalog (JSON) to model elements.

Linking is explicit and configuration driven: each catalog entry names the
SysML element it describes through a configured field (for example
``requirements[].sysml_definition``; ``requirementsCatalog`` in viewer.config.json, not configured by default). An entry is linked only when exactly one
element of the configured kinds has that name; otherwise a diagnostic is
emitted. Catalog content is reported separately from model content.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .model import Diagnostic, Element


def link_catalog(config: Optional[dict], base_dir: Path, elements: list[Element]) -> tuple[Optional[dict], list[Diagnostic]]:
    if not config:
        return None, []
    diags: list[Diagnostic] = []
    rel_path = config["path"]
    path = (base_dir / rel_path).resolve()
    label = config.get("label") or Path(rel_path).name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, [Diagnostic("warning", "CATALOG_NOT_FOUND", f"Requirement catalog '{rel_path}' not found",
                                 stage="catalog")]
    except json.JSONDecodeError as exc:
        return None, [Diagnostic("error", "CATALOG_INVALID", f"Requirement catalog '{rel_path}' is not valid JSON: {exc}",
                                 stage="catalog")]

    entries = data
    for key in (config.get("listField") or "").split("."):
        if key:
            entries = entries.get(key, []) if isinstance(entries, dict) else []
    id_field = config.get("idField", "id")
    name_field = config.get("elementNameField", "sysml_definition")
    kinds = set(config.get("elementKinds") or ["RequirementDefinition"])
    fields = config.get("displayFields") or []

    by_name: dict[str, list[Element]] = {}
    for e in elements:
        if e.kind in kinds and e.name:
            by_name.setdefault(e.name, []).append(e)

    out_entries: list[dict[str, Any]] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        ext_id = entry.get(id_field)
        element_name = entry.get(name_field)
        matches = by_name.get(element_name, []) if element_name else []
        rec: dict[str, Any] = {
            "externalId": ext_id,
            "elementName": element_name,
            "fields": {f: entry.get(f) for f in fields if f in entry},
        }
        if len(matches) == 1:
            rec["elementId"] = matches[0].id
            rec["status"] = "linked"
        elif not matches:
            rec["status"] = "unmatched"
            diags.append(Diagnostic("warning", "CATALOG_UNMATCHED",
                                    f"Catalog entry {ext_id} names '{element_name}', which is not a "
                                    f"{'/'.join(sorted(kinds))} in the model", stage="catalog"))
        else:
            rec["status"] = "ambiguous"
            rec["candidates"] = [m.id for m in matches]
            diags.append(Diagnostic("warning", "CATALOG_AMBIGUOUS",
                                    f"Catalog entry {ext_id} matches several elements named '{element_name}'",
                                    stage="catalog"))
        out_entries.append(rec)

    linked_ids = {r.get("elementId") for r in out_entries}
    for e in elements:
        if e.kind in kinds and e.id not in linked_ids:
            diags.append(Diagnostic("info", "CATALOG_MISSING_ENTRY",
                                    f"{e.id} has no entry in requirement catalog '{label}'",
                                    e.location.file, e.location.line, e.location.column, e, None, "catalog"))
    return {
        "label": label,
        "path": rel_path,
        "idField": id_field,
        "elementNameField": name_field,
        "note": "External catalog data, linked by explicit element name. Not part of the SysML model.",
        "entries": out_entries,
    }, diags
