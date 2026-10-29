#!/usr/bin/env python3
"""SysML v2 toolchain definition and release-line consistency. Standard library only.

toolchain/release.json defines the single pinned release line of the viewer: one Pilot lock, one generated ANTLR
parser, one standard library. Every consumer (viewer backend, validation CLI, installer, Docker build) resolves its
defaults here, so there is one source of truth for the versions in use.

Component locations (SYSML_VALIDATOR_PATH, SYSML_PILOT_HOME, SYSML_LIBRARY_PATH) may be set explicitly, but check()
rejects any combination whose components do not belong to the pinned release line: a modified parser, a parser of
another grammar release, another library release, an incompatible ANTLR runtime, or an image built for another
release.

    python toolchain/toolchain.py status                  # release line and installation
    python toolchain/toolchain.py check-definitions       # static coherence of the pinned definitions
    python toolchain/toolchain.py verify-parser --root DIR
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Mapping, Optional

REPO = Path(__file__).resolve().parents[1]
TOOLCHAIN_DIR = REPO / "toolchain"
RELEASE_FILE = TOOLCHAIN_DIR / "release.json"

HOME_ENV = "SYSML_TOOLCHAIN_HOME"            # host installation (default <repo>/.cache/toolchain)
INSTALLED_ENV = "SYSML_TOOLCHAIN_INSTALLED"  # Docker: description of the toolchain built into the image
# Name of the provider manifest written by the parser generator. It is part of the byte-pinned generated output
# (parser/generator/releases/*.json), so it keeps the name the generator was published with.
PARSER_MANIFEST = "parser-manifest.json"


class ToolchainError(RuntimeError):
    pass


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_sha256(files: Mapping[str, str]) -> str:
    """Same formula as parser/generator (grammargen.build.tree_sha256)."""
    return hashlib.sha256("".join(f"{k}:{files[k]}\n" for k in sorted(files)).encode()).hexdigest()


def rel(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


# -- definition -----------------------------------------------------------------------------------------------------

def definition() -> dict:
    if not RELEASE_FILE.is_file():
        raise ToolchainError(f"toolchain definition {rel(RELEASE_FILE)} not found")
    return load_json(RELEASE_FILE)


def release() -> str:
    return definition()["release"]


def pilot_lock_path() -> Path:
    return REPO / definition()["pilotLock"]


def library_release() -> str:
    return definition()["standardLibrary"]["release"]


# -- installations ----------------------------------------------------------------------------------------------------

def installed(environ: Optional[Mapping[str, str]] = None) -> Optional[dict]:
    """Description of the toolchain built into this Docker image (SYSML_TOOLCHAIN_INSTALLED), if any."""
    environ = os.environ if environ is None else environ
    path = environ.get(INSTALLED_ENV)
    if path and Path(path).is_file():
        return load_json(Path(path))
    return None


def install_home(environ: Optional[Mapping[str, str]] = None) -> Path:
    environ = os.environ if environ is None else environ
    base = environ.get(HOME_ENV)
    return Path(base).expanduser() if base else REPO / ".cache" / "toolchain"


def _python_root(path: Path) -> Optional[Path]:
    return path if (path / PARSER_MANIFEST).is_file() else None


def parser_root(environ: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """Installed parser: the image's toolchain, else the host installation (toolchain/install.py)."""
    inst = installed(environ)
    if inst and inst.get("release") == release() and inst.get("parserRoot"):
        root = _python_root(Path(inst["parserRoot"]))
        if root:
            return root.resolve()
    root = _python_root(install_home(environ) / "parser")
    return root.resolve() if root else None


@functools.lru_cache(maxsize=32)
def _identify(root: str, stamp: tuple) -> dict:
    path = Path(root)
    manifest_file = path / PARSER_MANIFEST
    if not manifest_file.is_file():
        return {"provider": "unknown", "release": None, "modified": []}
    m = load_json(manifest_file)
    changed = sorted(r for r, d in m["artifacts"].items() if not (path / r).is_file() or sha256_file(path / r) != d)
    return {"provider": m["provider"]["kind"], "name": m["provider"]["name"], "release": m["release"],
            "artifactTreeSha256": m["artifactTreeSha256"], "modified": changed,
            "manifestTreeConsistent": tree_sha256(m["artifacts"]) == m["artifactTreeSha256"]}


def identify_parser(root: Path) -> dict:
    """Provider kind, grammar release and integrity of a parser python root."""
    root = Path(root).resolve()
    files = [root / PARSER_MANIFEST] + sorted(root.rglob("*Parser.py"))
    stamp = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.is_file())
    return dict(_identify(str(root), stamp))


def antlr_runtime_version() -> Optional[str]:
    try:
        from importlib.metadata import version

        return version("antlr4-python3-runtime")
    except Exception:
        return None


# -- consistency ------------------------------------------------------------------------------------------------------

def check(parser: Optional[Path] = None, library: Optional[str] = None, antlr_runtime: Optional[str] = None,
          environ: Optional[Mapping[str, str]] = None) -> dict:
    """Do the components actually in use belong to the pinned release line? Missing components are not reported here
    (each tool reports them as TOOL_ERROR); mismatched ones are.

    parser: python root of the ANTLR parser in use; library: standard-library release used by the viewer;
    antlr_runtime: installed antlr4-python3-runtime version."""
    environ = os.environ if environ is None else environ
    problems: list[str] = []
    try:
        d = definition()
    except (ToolchainError, OSError, ValueError) as e:
        return {"release": None, "consistent": False, "problems": [str(e)]}
    ln, par = d["releaseLine"], d["parser"]
    lock_path = REPO / d["pilotLock"]
    lock = load_json(lock_path) if lock_path.is_file() else None
    inst = installed(environ)
    if inst and inst.get("release") != d["release"]:
        problems.append(f"this image was built for toolchain {inst.get('release')}, but the definition is "
                        f"{d['release']}; rebuild the image (docker compose build)")
    if lock is None:
        problems.append(f"Pilot lock {rel(lock_path)} not found")
    elif (lock["pilot"]["tag"], lock["pilot"]["version"]) != (ln["pilotTag"], ln["pilotVersion"]):
        problems.append(f"Pilot {lock['pilot']['version']} (tag {lock['pilot']['tag']}) does not belong to release "
                        f"line {d['release']} (Pilot {ln['pilotVersion']})")
    elif lock["standardLibrary"]["release"] != d["standardLibrary"]["release"]:
        problems.append(f"Pilot lock bundles library {lock['standardLibrary']['release']}, release line "
                        f"{d['release']} uses {d['standardLibrary']['release']}")
    parser_info = None
    if parser is not None:
        parser_info = identify_parser(parser)
        if parser_info["provider"] == "unknown":
            problems.append(f"ANTLR parser at {parser} is not a parser generated by parser/generator")
        else:
            if parser_info["modified"]:
                problems.append(f"ANTLR parser artifacts modified: {', '.join(parser_info['modified'][:5])}")
            if parser_info.get("manifestTreeConsistent") is False:
                problems.append("ANTLR parser manifest is inconsistent (artifact tree hash)")
            if (parser_info["provider"], parser_info["release"], parser_info.get("artifactTreeSha256")) != (
                    par["provider"], d["release"], par["artifactTreeSha256"]):
                tree = parser_info.get("artifactTreeSha256") or ""
                problems.append(f"ANTLR parser {parser_info.get('name')} (grammar {parser_info['release']}, tree "
                                f"{tree[:12]}) is not the parser of release line {d['release']}")
    if library is not None and library != d["standardLibrary"]["release"]:
        problems.append(f"standard library {library} selected, release line {d['release']} uses "
                        f"{d['standardLibrary']['release']}")
    required = par["antlrRuntime"].split("==")[-1]
    if antlr_runtime is not None and antlr_runtime != required:
        problems.append(f"antlr4-python3-runtime {antlr_runtime} installed, release line {d['release']} needs {required}")
    return {"release": d["release"], "pilotLock": rel(lock_path),
            "parser": parser_info and {k: parser_info.get(k) for k in ("provider", "name", "release",
                                                                       "artifactTreeSha256")},
            "library": library, "consistent": not problems, "problems": problems}


def check_definitions() -> list[str]:
    """Static coherence of the pinned definitions (no network, no installation)."""
    problems: list[str] = []
    try:
        d = definition()
    except ToolchainError as e:
        return [str(e)]
    p = problems.append
    ln = d["releaseLine"]
    for key in ("pilotCommit", "releaseCommit"):
        if not re.fullmatch(r"[0-9a-f]{40}", ln.get(key) or ""):
            p(f"{key} is not an immutable 40-character commit: {ln.get(key)!r}")
    lock_path = REPO / d["pilotLock"]
    if not lock_path.is_file():
        return problems + [f"Pilot lock {d['pilotLock']} missing"]
    lock, lib = load_json(lock_path), d["standardLibrary"]
    for what, actual, expected in (
            ("Pilot lock tag", lock["pilot"]["tag"], ln["pilotTag"]),
            ("Pilot lock commit", lock["pilot"]["commit"], ln["pilotCommit"]),
            ("Pilot lock version", lock["pilot"]["version"], ln["pilotVersion"]),
            ("Pilot lock release tag", lock["release"]["tag"], ln["releaseTag"]),
            ("Pilot lock release commit", lock["release"]["commit"], ln["releaseCommit"]),
            ("Pilot lock library release", lock["standardLibrary"]["release"], lib["release"]),
            ("Pilot lock library commit", lock["standardLibrary"]["commit"], lib["commit"]),
            ("Pilot lock library manifest", lock["standardLibrary"]["manifest"], lib["manifest"])):
        if actual != expected:
            p(f"{what} is {actual!r}, release line says {expected!r}")
    dist = lock["pilot"]["distribution"]
    if not re.fullmatch(r"[0-9a-f]{64}", dist.get("sha256", "")):
        p("Pilot distribution has no pinned sha256")
    if re.search(r"latest|master|main|/HEAD", dist["url"]):
        p(f"floating Pilot distribution URL {dist['url']}")
    manifest_path = REPO / lib["manifest"]
    if not manifest_path.is_file():
        p(f"library manifest {lib['manifest']} missing")
    else:
        m = load_json(manifest_path)
        if (m["release"], m["commit"], len(m["files"])) != (lib["release"], lib["commit"], lib["fileCount"]):
            p(f"library manifest describes {m['release']} {m['commit'][:10]} ({len(m['files'])} files)")
    par = d["parser"]
    gen_path = REPO / par["definition"]
    if not gen_path.is_file():
        return problems + [f"parser definition {par['definition']} missing"]
    gen = load_json(gen_path)
    for what, actual, expected in (("generator release", gen["release"], d["release"]),
                                   ("generator source tag", gen["pilot"]["tag"], ln["pilotTag"]),
                                   ("generator source commit", gen["pilot"]["commit"], ln["pilotCommit"]),
                                   ("generator Pilot version", gen["pilot"]["version"], ln["pilotVersion"]),
                                   ("generator ANTLR runtime", gen["antlr"]["pythonRuntime"], par["antlrRuntime"]),
                                   ("parser artifact tree", tree_sha256(gen["expectedArtifacts"]),
                                    par["artifactTreeSha256"])):
        if actual != expected:
            p(f"{what} is {actual!r}, release line says {expected!r}")
    if re.search(r"latest|master|main|/HEAD", gen["antlr"]["jarUrl"]):
        p(f"floating ANTLR jar URL {gen['antlr']['jarUrl']}")
    return problems


def verify_parser(root: Path) -> list[str]:
    """Hash every artifact of an installed parser against the release definition (not only its own manifest)."""
    d = definition()["parser"]
    py_root = _python_root(Path(root))
    if py_root is None:
        return [f"no parser at {root}"]
    py_root = py_root.resolve()
    expected = load_json(REPO / d["definition"])["expectedArtifacts"]
    problems = [f"{r}: {'missing' if not (py_root / r).is_file() else 'sha256 mismatch'}"
                for r, h in sorted(expected.items())
                if not (py_root / r).is_file() or sha256_file(py_root / r) != h]
    info = identify_parser(py_root)
    if info.get("artifactTreeSha256") != d["artifactTreeSha256"]:
        problems.append(f"artifact tree {info.get('artifactTreeSha256')} != {d['artifactTreeSha256']}")
    return problems


def status(environ: Optional[Mapping[str, str]] = None) -> dict:
    d = definition()
    root = parser_root(environ)
    return {"release": d["release"], "pilot": d["releaseLine"]["pilotVersion"],
            "library": d["standardLibrary"]["release"], "parserProvider": d["parser"]["provider"],
            "parserRoot": str(root) if root else None, "installed": installed(environ)}


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="toolchain.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("check-definitions")
    p = sub.add_parser("verify-parser")
    p.add_argument("--root", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(status(), indent=2))
        return 0
    if args.cmd == "check-definitions":
        problems = check_definitions()
        for x in problems:
            print(f"PROBLEM {x}")
        print(f"toolchain definition {release()}: {'consistent' if not problems else f'{len(problems)} problem(s)'}")
        return 1 if problems else 0
    problems = verify_parser(args.root)
    for x in problems:
        print(f"PROBLEM {x}")
    print(f"parser {'verified' if not problems else 'NOT verified'} against release {release()}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
