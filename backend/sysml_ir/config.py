"""Viewer configuration (model location, catalog, validator path, toolchain).

Paths inside the config file are relative to the config file itself, so the
configuration is portable across machines and between Windows and WSL.

``toolchain`` names the pinned toolchain definition (toolchain/release.json). When it is set, the parser and the
standard-library release default to those of that release line, the same ones the official Pilot validation uses;
``standardLibrary.path`` may contain ``{release}``.

``SYSML_MODEL_DIR`` overrides ``modelDir`` (for example to point a local checkout at another model directory).
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .stdlib import LibraryConfig, library_config_from
from .validator_adapter import ENV_VAR

VIEWER_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = VIEWER_ROOT / "viewer.config.json"
MODEL_DIR_ENV = "SYSML_MODEL_DIR"


@dataclass
class ViewerConfig:
    model_name: str
    model_dir: Path
    include_suffixes: tuple[str, ...] = (".sysml",)
    exclude_dirs: tuple[str, ...] = ("node_modules", ".git", "dist", "__pycache__")
    validator_path: Optional[str] = None
    requirements_catalog: Optional[dict] = None
    base_dir: Path = field(default_factory=lambda: VIEWER_ROOT)
    standard_library: Optional[LibraryConfig] = None
    toolchain: Optional[Path] = None  # toolchain/release.json


def toolchain_module(definition: Optional[Path]):
    """The toolchain resolver next to the definition (toolchain/toolchain.py), or None if not configured."""
    if definition is None or not definition.is_file() or not (definition.parent / "toolchain.py").is_file():
        return None
    if str(definition.parent) not in sys.path:
        sys.path.insert(0, str(definition.parent))
    return importlib.import_module("toolchain")


def toolchain_check(config: ViewerConfig, parser_root: Optional[Path]) -> Optional[dict]:
    """Do the viewer's parser and standard library belong to the pinned release line? None if not configured."""
    tc = toolchain_module(config.toolchain)
    if tc is None:
        return None
    lib = config.standard_library.release if config.standard_library else None
    return tc.check(parser=parser_root, library=lib, antlr_runtime=tc.antlr_runtime_version())


def load_config(path: Optional[Path] = None, model_dir: Optional[str] = None,
                validator_path: Optional[str] = None, library_path: Optional[str] = None,
                no_library: bool = False) -> ViewerConfig:
    path = Path(path) if path else DEFAULT_CONFIG
    raw: dict = {}
    if path.is_file():
        raw = json.loads(path.read_text(encoding="utf-8"))
    base = path.resolve().parent if path.is_file() else VIEWER_ROOT
    model_dir = model_dir or os.environ.get(MODEL_DIR_ENV) or None
    mdir = model_dir or raw.get("modelDir") or "."
    mdir_path = Path(mdir)
    if not mdir_path.is_absolute():
        mdir_path = (Path.cwd() / mdir_path) if model_dir else (base / mdir_path)
    definition = (base / raw["toolchain"]).resolve() if raw.get("toolchain") else None
    tc = toolchain_module(definition)
    # precedence: --validator, then SYSML_VALIDATOR_PATH, then config "validatorPath", then the installed parser of
    # the pinned toolchain release
    vpath = validator_path
    if not vpath and not os.environ.get(ENV_VAR) and raw.get("validatorPath"):
        vpath = raw["validatorPath"]
        if not Path(vpath).is_absolute():
            vpath = str((base / vpath).resolve())
    if not vpath and not os.environ.get(ENV_VAR) and tc:
        # never fall back to another parser: an uninstalled one is reported as missing
        vpath = str(tc.parser_root() or tc.install_home() / "parser")
    catalog = raw.get("requirementsCatalog") if not model_dir else None
    return ViewerConfig(
        model_name=(mdir_path.resolve().name if model_dir else raw.get("modelName")) or mdir_path.resolve().name,
        model_dir=mdir_path.resolve(),
        include_suffixes=tuple(raw.get("includeSuffixes") or (".sysml",)),
        validator_path=vpath,
        requirements_catalog=catalog,
        base_dir=base,
        # the standard library is a dependency of every model, so it also applies with --model-dir
        standard_library=library_config_from(raw.get("standardLibrary"), base, library_path, no_library,
                                             cache_dir=VIEWER_ROOT / ".cache" / "sysml-library-index",
                                             default_release=tc.library_release() if tc else None),
        toolchain=definition if tc else None,
    )
