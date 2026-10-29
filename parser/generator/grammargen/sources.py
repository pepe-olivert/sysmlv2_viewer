"""Pinned grammar sources: acquisition (sparse git checkout of an immutable commit) and integrity verification."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

RELEASES_DIR = Path(__file__).resolve().parents[1] / "releases"


class SourceError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_release(release: str, releases_dir: Path = RELEASES_DIR) -> dict:
    path = releases_dir / f"{release}.json"
    if not path.is_file():
        known = sorted(p.stem for p in releases_dir.glob("*.json"))
        raise SourceError(f"no release definition {path.name}; known releases: {', '.join(known)}")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if cfg.get("release") != release:
        raise SourceError(f"{path.name} declares release {cfg.get('release')!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", cfg["pilot"]["commit"]):
        raise SourceError(f"{path.name}: pilot.commit must be a full 40-character commit SHA")
    return cfg


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def fetch_sources(cfg: dict, dest: Path) -> None:
    """Sparse, shallow checkout of exactly the pinned files at the pinned commit (never a branch or tag)."""
    if not shutil.which("git"):
        raise SourceError("git is required to fetch the grammar sources")
    if dest.exists() and any(dest.iterdir()):
        raise SourceError(f"destination {dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    paths = ["/" + p for p in sorted(cfg["sources"])]
    steps = [("init", "-q"), ("remote", "add", "origin", cfg["pilot"]["repository"]),
             ("sparse-checkout", "set", "--no-cone", *paths),
             ("fetch", "-q", "--depth", "1", "origin", cfg["pilot"]["commit"]),
             ("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD")]
    for args in steps:
        r = _git(dest, *args)
        if r.returncode != 0:
            raise SourceError(f"git {' '.join(args[:2])} failed: {r.stderr.strip()}")


def verify_sources(cfg: dict, root: Path) -> dict:
    """Check every pinned source file's SHA-256 (and the commit when ``root`` is a git checkout)."""
    problems, files = [], {}
    for rel, meta in sorted(cfg["sources"].items()):
        p = root / rel
        if not p.is_file():
            problems.append(f"missing {rel}")
            continue
        digest = sha256_file(p)
        files[rel] = digest
        if digest != meta["sha256"]:
            problems.append(f"sha256 mismatch {rel}: {digest} != pinned {meta['sha256']}")
    commit = None
    if (root / ".git").exists() and shutil.which("git"):
        commit = _git(root, "rev-parse", "HEAD").stdout.strip() or None
        if commit != cfg["pilot"]["commit"]:
            problems.append(f"checkout is at {commit}, release pins {cfg['pilot']['commit']}")
    return {"ok": not problems, "problems": problems, "files": files, "commit": commit}


# -- Xtext grammar declarations ----------------------------------------------------------------------------------------

_DECL = re.compile(r"^\s*grammar\s+([\w.]+)(?:\s+with\s+([\w.]+(?:\s*,\s*[\w.]+)*))?(?:\s+hidden\s*\(([^)]*)\))?",
                   re.MULTILINE)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", text)


def xtext_declaration(text: str) -> dict:
    """Name, super grammars and grammar-level ``hidden(..)`` terminals of an Xtext grammar."""
    body = _strip_comments(text)
    m = _DECL.search(body)
    if not m:
        raise SourceError("no 'grammar' declaration found in Xtext grammar")
    # a rule-level hidden() changes token handling inside that rule only; the converter does not support it
    if len(re.findall(r"\bhidden\s*\(", body)) > (1 if m.group(3) is not None else 0):
        raise SourceError(f"Xtext grammar {m.group(1)} declares rule-level hidden() terminals (unsupported)")
    return {"name": m.group(1),
            "with": [s.strip() for s in (m.group(2) or "").split(",") if s.strip()],
            "hidden": [s.strip() for s in m.group(3).split(",") if s.strip()] if m.group(3) is not None else None}


def hidden_terminals(grammar_name: str, xtexts: dict[str, dict]) -> list[str]:
    """Effective hidden terminals: declared on the grammar, else inherited along its 'with' chain (Xtext rule)."""
    seen = set()
    name = grammar_name
    while name not in seen:
        seen.add(name)
        decl = xtexts.get(name)
        if decl is None:
            raise SourceError(f"Xtext grammar {name} is not among the pinned sources")
        if decl["hidden"] is not None:
            return decl["hidden"]
        if len(decl["with"]) != 1:
            raise SourceError(f"Xtext grammar {name} has no hidden() and {len(decl['with'])} super grammars")
        name = decl["with"][0]
    raise SourceError(f"cyclic Xtext grammar inheritance at {name}")
