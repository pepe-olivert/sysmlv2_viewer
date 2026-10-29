"""In-memory model objects produced by the extractor and completed by the resolver."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Location:
    file: str
    line: int
    column: int
    end_line: int
    end_column: int

    def to_json(self) -> dict:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "endLine": self.end_line,
            "endColumn": self.end_column,
        }


@dataclass
class Ref:
    """A textual reference as written in the source.

    ``chain`` is a feature chain (``a.b.c``) whose segments are qualified names
    (``P::Q::R``); a plain qualified name is a one-segment chain.
    """

    text: str
    chain: list[list[str]]
    conjugated: bool = False
    global_scope: bool = False  # 2026-08 '$::': the first segment is looked up in the global namespace only

    @property
    def is_chain(self) -> bool:
        return len(self.chain) > 1

    def to_json(self) -> dict:
        out: dict[str, Any] = {"text": self.text, "segments": ["::".join(s) for s in self.chain]}
        if self.conjugated:
            out["conjugated"] = True
        if self.global_scope:
            out["global"] = True
        return out


@dataclass
class Element:
    kind: str
    category: str  # package | definition | usage | relationship
    name: Optional[str]
    short_name: Optional[str]
    owner: Optional["Element"]
    location: Location
    keyword: Optional[str] = None
    modifiers: dict = field(default_factory=dict)
    multiplicity: Optional[dict] = None
    value: Optional[dict] = None
    documentation: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)
    owned: list["Element"] = field(default_factory=list)
    relationships: list["Relationship"] = field(default_factory=list)  # relationships this element owns
    id: str = ""
    qualified_name: Optional[str] = None
    in_error_region: bool = False
    origin: str = "model"  # "model" or "library" (external standard library dependency)

    def __repr__(self) -> str:  # keep debugging output short
        return f"<{self.kind} {self.id or self.name}>"


@dataclass
class Relationship:
    type: str
    owner: Optional[Element]  # element that owns / declares the relationship
    location: Location
    source: Optional[Element] = None
    source_ref: Optional[Ref] = None
    target: Optional[Element] = None
    target_ref: Optional[Ref] = None
    scope: Optional[Element] = None  # namespace where refs are resolved (None = global)
    exclude_self: Optional[Element] = None
    attributes: dict = field(default_factory=dict)
    # filled by the resolver
    id: str = ""
    status: str = "pending"
    source_status: Optional[str] = None
    target_status: Optional[str] = None
    message: Optional[str] = None
    candidates: list[Element] = field(default_factory=list)
    target_path: list[Element] = field(default_factory=list)
    source_path: list[Element] = field(default_factory=list)


@dataclass
class Diagnostic:
    severity: str  # error | warning | info
    code: str
    message: str
    file: Optional[str] = None
    line: Optional[int] = None
    column: Optional[int] = None
    element: Optional[Element] = None
    relationship: Optional[Relationship] = None
    stage: str = "extraction"  # parse | extraction | resolution | catalog | discovery

    def sort_key(self):
        return (self.file or "", self.line or 0, self.column or 0, self.code, self.message)

    def to_json(self) -> dict:
        out: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "stage": self.stage,
            "message": self.message,
        }
        if self.file is not None:
            out["file"] = self.file
        if self.line is not None:
            out["line"] = self.line
            out["column"] = self.column
        if self.element is not None:
            out["elementId"] = self.element.id
        if self.relationship is not None:
            out["relationshipId"] = self.relationship.id
        return out
