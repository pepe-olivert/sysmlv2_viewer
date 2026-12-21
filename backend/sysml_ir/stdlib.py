"""Loading of the official SysML v2 standard library as an external dependency.

The library sources (``sysml.library/`` of Systems-Modeling/SysML-v2-Release) are
not part of this repository. They are installed and verified by ``toolchain/install.py`` (at Docker build time)
and loaded from there:

* ``.kerml`` files are parsed with the validator's KerML grammar, ``.sysml`` files
  with its SysML grammar, and both go through the same listener extractor;
* every file is checked against a SHA-256 manifest of the pinned release, so a
  different or modified library is reported instead of silently used;
* extraction results are cached per file content hash (the library is immutable),
  so only the first load pays the parsing cost.

Library elements keep their official qualified names (e.g. ``ScalarValues::Real``)
and are registered as root namespaces of the global scope, exactly like model
packages. Nothing is imported implicitly.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import pickle
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .extractor import extract
from .model import Diagnostic, Element, Relationship
from .validator_adapter import SysMLv2ParserAdapter

ENV_LIBRARY_PATH = "SYSML_LIBRARY_PATH"
ENV_LIBRARY_RELEASE = "SYSML_LIBRARY_RELEASE"  # selects the manifest of another library release
LIBRARY_PREFIX = "sysml.library/"  # prefix of library file paths in the IR (never a model path)
MANIFEST_DIR = Path(__file__).resolve().parent / "stdlib_manifests"
_CACHE_FORMAT = 2  # 2: cached results also keep the extraction diagnostics
# Read-only index prebuilt in the Docker image; consulted when the writable cache lacks an entry (for example a
# persisted volume written by an older extractor), so that a rebuilt image never re-parses its own library.
ENV_SEED_INDEX = "SYSML_LIBRARY_INDEX"


@dataclass
class LibraryConfig:
    release: str
    path: Optional[Path]  # directory containing 'Kernel Libraries', 'Systems Library', ...
    include: tuple[str, ...] = ("**/*.kerml", "**/*.sysml")
    cache_dir: Optional[Path] = None
    path_source: str = "config"  # config | env | cli


@dataclass
class LibraryLoad:
    info: dict
    elements: list[Element] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    roots_by_file: dict[str, list[Element]] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    files: dict[str, Path] = field(default_factory=dict)  # IR path -> absolute path
    # extraction diagnostics of library files (UNSUPPORTED_CONSTRUCT, ...). Kept out of the IR, whose diagnostics
    # describe the model; reported by `python -m sysml_ir report`.
    extraction_diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def loaded(self) -> bool:
        return self.info.get("status") in ("loaded", "loaded-unverified", "loaded-modified")


def load_manifest(release: str) -> Optional[dict]:
    path = MANIFEST_DIR / f"{release}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def discover_library(root: Path, include: tuple[str, ...]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in (".kerml", ".sysml"):
            continue
        rel = p.relative_to(root).as_posix()
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat.removeprefix("**/")) for pat in include):
            out[rel] = p
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code_fingerprint(adapter: SysMLv2ParserAdapter) -> str:
    """Changes whenever the extractor or the validator's generated parsers change."""
    h = hashlib.sha256(str(_CACHE_FORMAT).encode())
    here = Path(__file__).resolve().parent
    for name in ("extractor.py", "model.py"):
        h.update((here / name).read_bytes())
    for mod in (adapter.parser_cls, adapter.kerml_parser_cls):
        h.update(Path(sys.modules[mod.__module__].__file__).read_bytes())
    return h.hexdigest()[:16]


def load_standard_library(cfg: Optional[LibraryConfig], adapter: SysMLv2ParserAdapter) -> LibraryLoad:
    if cfg is None or cfg.path is None:
        return LibraryLoad(info={"status": "disabled"}, diagnostics=[Diagnostic(
            "warning", "STANDARD_LIBRARY_DISABLED",
            "The SysML v2 standard library is not configured; references to library elements cannot be resolved",
            stage="library")])

    manifest = load_manifest(cfg.release)
    info: dict = {
        "name": "SysML v2 standard library",
        "release": cfg.release,
        "repository": manifest.get("repository") if manifest else None,
        "commit": manifest.get("commit") if manifest else None,
        "pathSource": cfg.path_source,
        "pathPrefix": LIBRARY_PREFIX,
    }
    root = cfg.path
    if not root.is_dir():
        info["status"] = "missing"
        return LibraryLoad(info=info, diagnostics=[Diagnostic(
            "error", "STANDARD_LIBRARY_NOT_FOUND",
            f"Standard library release {cfg.release} not found at '{root.name}' (configured via {cfg.path_source}). "
            f"Install it with: python toolchain/install.py (or rebuild the Docker image)",
            stage="library")])

    files = discover_library(root, cfg.include)
    load = LibraryLoad(info=info, files={LIBRARY_PREFIX + rel: p for rel, p in files.items()})
    if not files:
        info["status"] = "missing"
        load.diagnostics.append(Diagnostic("error", "STANDARD_LIBRARY_NOT_FOUND",
                                           f"No .kerml/.sysml files found in the standard library directory '{root.name}'",
                                           stage="library"))
        return load

    # --- integrity / version check against the pinned manifest
    hashes = {rel: _sha256(p) for rel, p in files.items()}
    status = "loaded"
    if manifest is None:
        status = "loaded-unverified"
        load.diagnostics.append(Diagnostic(
            "warning", "STANDARD_LIBRARY_UNVERIFIED",
            f"No manifest for library release '{cfg.release}'; its files cannot be verified against the "
            f"validator-compatible release", stage="library"))
    else:
        expected = manifest["files"]
        selected = {rel for rel in expected if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat.removeprefix("**/"))
                                                   for pat in cfg.include)}
        changed = sorted(rel for rel in hashes if rel in expected and expected[rel] != hashes[rel])
        unknown = sorted(rel for rel in hashes if rel not in expected)
        missing = sorted(selected - set(hashes))
        if changed or unknown or missing:
            status = "loaded-modified"
            parts = []
            for label, items in (("modified", changed), ("not in release", unknown), ("missing", missing)):
                if items:
                    parts.append(f"{len(items)} {label} (e.g. {items[0]})")
            load.diagnostics.append(Diagnostic(
                "warning", "STANDARD_LIBRARY_MODIFIED",
                f"Standard library files differ from release {cfg.release} ({manifest['commit'][:10]}): "
                + "; ".join(parts), stage="library"))
        info["verifiedFiles"] = len(hashes) - len(changed) - len(unknown)

    # --- parse + extract (cached per content hash)
    fingerprint = _code_fingerprint(adapter)
    cache_dir = cfg.cache_dir
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
    seed_dir = Path(os.environ[ENV_SEED_INDEX]) if os.environ.get(ENV_SEED_INDEX) else None
    if seed_dir is not None and cache_dir is not None and seed_dir.resolve() == cache_dir.resolve():
        seed_dir = None
    cache_hits = parse_errors = 0
    for rel, path in files.items():
        ir_path = LIBRARY_PREFIX + rel
        cache_file = cache_dir / f"{hashes[rel]}-{fingerprint}.pickle" if cache_dir else None
        result = None
        sources = [cache_file] if cache_file is not None else []
        if cache_file is not None and seed_dir is not None:
            sources.append(seed_dir / cache_file.name)
        for source in sources:
            if not source.is_file():
                continue
            try:
                with source.open("rb") as fh:
                    result = pickle.load(fh)
                cache_hits += 1
                break
            except Exception:  # corrupt / incompatible cache entry: try the next source, else re-parse
                result = None
        if result is None:
            dialect = "kerml" if path.suffix == ".kerml" else "sysml"
            parsed = adapter.parse_text(path.read_text(encoding="utf-8"), dialect)
            ex = extract(parsed, ir_path, adapter.listener_for(dialect))
            errors = [(e.line, e.column, e.message) for e in parsed.errors]
            notes = [(d.severity, d.code, d.message, d.line, d.column) for d in ex.diagnostics]
            result = (ex.elements, ex.relationships, ex.roots, errors, notes)
            if cache_file is not None:
                limit = sys.getrecursionlimit()
                sys.setrecursionlimit(max(limit, 20000))
                # written to a private temporary file and renamed, so a concurrent build that shares the cache never
                # reads a truncated entry (it reads the previous complete file or the new one)
                tmp = cache_file.with_name(f".{cache_file.name}.{os.getpid()}.tmp")
                try:
                    with tmp.open("wb") as fh:
                        pickle.dump(result, fh, protocol=pickle.HIGHEST_PROTOCOL)
                    os.replace(tmp, cache_file)
                except OSError:
                    pass          # the cache is an optimisation: a failed write leaves the extraction as it is
                finally:
                    sys.setrecursionlimit(limit)
                    tmp.unlink(missing_ok=True)       # nothing left behind after a failed write
        elements, relationships, roots, errors, notes = result
        for severity, code, message, line, col in notes:
            load.extraction_diagnostics.append(Diagnostic(severity, code, message, ir_path, line, col, stage="library"))
        for el in elements:
            el.origin = "library"
        load.elements.extend(elements)
        load.relationships.extend(relationships)
        load.roots_by_file[ir_path] = roots
        if errors:
            parse_errors += len(errors)
            line, col, msg = errors[0]
            load.diagnostics.append(Diagnostic(
                "error", "STANDARD_LIBRARY_PARSE_ERROR",
                f"{len(errors)} syntax error(s) in library file; first: {msg}", ir_path, line, col, stage="library"))

    info.update({
        "status": status,
        "files": len(files),
        "parseErrors": parse_errors,
        "elements": len(load.elements),
        "relationships": len(load.relationships),
        "packages": sorted(e.name for roots in load.roots_by_file.values() for e in roots if e.category == "package" and e.name),
        "cacheHits": cache_hits,
    })
    return load


def library_config_from(raw: Optional[dict], base: Path, cli_path: Optional[str], disabled: bool,
                        cache_dir: Path, default_release: Optional[str] = None) -> Optional[LibraryConfig]:
    """Precedence for the location: --library, then SYSML_LIBRARY_PATH, then config 'standardLibrary.path' (where
    '{release}' is replaced by the release). Release: SYSML_LIBRARY_RELEASE, then config 'standardLibrary.release',
    then the library release of the pinned toolchain (default_release). Without any of them the library is
    loaded unverified."""
    if disabled:
        return None
    raw = raw or {}
    release = os.environ.get(ENV_LIBRARY_RELEASE) or raw.get("release") or default_release or "unspecified"
    include = tuple(raw.get("include") or ("**/*.kerml", "**/*.sysml"))
    if cli_path:
        path, source = Path(cli_path).expanduser(), "cli"
    elif os.environ.get(ENV_LIBRARY_PATH):
        path, source = Path(os.environ[ENV_LIBRARY_PATH]).expanduser(), "env"
    elif raw.get("path"):
        path, source = Path(raw["path"].replace("{release}", release)), "config"
        if not path.is_absolute():
            path = base / path
    else:
        return None
    return LibraryConfig(release=release, path=path.resolve(), include=include, cache_dir=cache_dir, path_source=source)
