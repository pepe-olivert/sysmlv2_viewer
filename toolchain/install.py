#!/usr/bin/env python3
"""Install the pinned SysML v2 toolchain: ANTLR parser, Pilot Implementation and standard library.

    python toolchain/install.py [--prefix DIR] [--offline]      # default prefix: .cache/toolchain (git-ignored)
    python toolchain/install.py verify [--prefix DIR]           # installed components against the definitions

Layout under the prefix:

    parser/                 ANTLR 4 parser generated from the pinned Pilot grammar     (SYSML_VALIDATOR_PATH)
    pilot/<version>/        Pilot jar, bundled sysml.library, compiled runner          (SYSML_PILOT_HOME=<prefix>/pilot)
    stdlib/sysml.library    standard library used by the viewer, verified copy         (SYSML_LIBRARY_PATH)
    generator-inputs/       pinned grammar sources and ANTLR jar (generator tests)
    installed.json          what was installed                                         (SYSML_TOOLCHAIN_INSTALLED)

Every step verifies a pinned hash: the grammar sources and the git commit they come from, the ANTLR jar, the
generated parser (reproduced byte for byte against toolchain/release.json), the Pilot distribution archive and jar,
and every standard library file. Any mismatch is an error; nothing is replaced silently. Network is used only for
parts that are absent (none with --offline).

Exit codes: 0 installed / verified; 1 verification failed; 3 tool error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
TOOLCHAIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLCHAIN_DIR))
import toolchain  # noqa: E402

REPO = toolchain.REPO
GENERATE = REPO / "parser" / "generator" / "generate.py"
VALIDATE = REPO / "validation" / "validate.py"


class InstallError(RuntimeError):
    pass


def _run(argv: list, env: dict, log) -> subprocess.CompletedProcess:
    log("$ " + " ".join(str(a) for a in argv))
    return subprocess.run([str(a) for a in argv], cwd=REPO, env=env, capture_output=True, text=True, timeout=7200)


def _gen(*args, env: dict, log) -> None:
    r = _run([sys.executable, "-B", GENERATE, *args], env, log)
    if r.returncode != 0:
        raise InstallError(f"generate.py {args[0]} failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-1500:]}")
    if r.stdout.strip():
        log(r.stdout.strip().splitlines()[-1])


def _library_files(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): toolchain.sha256_file(p) for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix in (".sysml", ".kerml")} if root.is_dir() else {}


def verify_library_dir(root: Path) -> list[str]:
    manifest = toolchain.load_json(REPO / toolchain.definition()["standardLibrary"]["manifest"])
    actual, expected = _library_files(root), manifest["files"]
    if not actual:
        return [f"no standard library at {root}"]
    bad = sorted(k for k in set(actual) | set(expected) if actual.get(k) != expected.get(k))
    return [f"{len(bad)} file(s) differ from the {manifest['release']} manifest (e.g. {bad[0]})"] if bad else []


def prepare_parser(release: str, work: Path, target: Path, offline: bool, env: dict, log) -> dict:
    cfg = toolchain.load_json(REPO / toolchain.definition()["parser"]["definition"])
    src = work / "sources" / release
    jar = work / "antlr" / Path(cfg["antlr"]["jarUrl"]).name
    if not src.is_dir():
        if offline:
            raise InstallError(f"grammar sources of {release} missing in {src} (offline)")
        _gen("fetch", "--release", release, "--dest", src, env=env, log=log)
    if not jar.is_file() and offline:
        raise InstallError(f"ANTLR jar missing in {jar} (offline)")
    _gen("fetch-antlr", "--release", release, "--dest", jar, env=env, log=log)
    if not target.is_dir():
        _gen("build", "--release", release, "--sources", src, "--antlr-jar", jar, "--out", target, env=env, log=log)
    _gen("verify", "--root", target, "--release", release, "--import", env=env, log=log)
    manifest = toolchain.load_json(target / toolchain.PARSER_MANIFEST)
    return {"provider": manifest["provider"]["kind"], "name": manifest["provider"]["name"],
            "artifactTreeSha256": manifest["artifactTreeSha256"],
            "reproducibility": manifest["reproducibility"]["status"]}


def install(prefix: Path, offline: bool = False, log=print) -> dict:
    d = toolchain.definition()
    release = d["release"]
    problems = toolchain.check_definitions()
    if problems:
        raise InstallError("toolchain definitions are inconsistent:\n  " + "\n  ".join(problems))
    runtime = toolchain.antlr_runtime_version()
    need = d["parser"]["antlrRuntime"].split("==")[-1]
    if runtime != need:
        raise InstallError(f"antlr4-python3-runtime {runtime} installed; release {release} needs {need}")
    home = prefix.resolve()
    home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in (toolchain.INSTALLED_ENV,)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    parser_dir = home / "parser"
    parser_info = prepare_parser(release, home / "generator-inputs", parser_dir, offline, env, log)
    problems = toolchain.verify_parser(parser_dir)
    if problems:
        raise InstallError(f"installed parser of {release} does not verify: {problems}")

    lock = toolchain.load_json(toolchain.pilot_lock_path())
    pilot_home = home / "pilot"
    env = dict(env, SYSML_VALIDATOR_PATH=str(parser_dir), SYSML_PILOT_HOME=str(pilot_home),
               SYSML_TOOLCHAIN_HOME=str(home))
    r = _run([sys.executable, "-B", VALIDATE, "setup", *(["--offline"] if offline else [])], env, log)
    if r.returncode != 0:
        raise InstallError(f"Pilot setup failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-2000:]}")
    installed = toolchain.load_json(pilot_home / lock["pilot"]["version"] / "INSTALLED.json")

    lib_release = d["standardLibrary"]["release"]
    bundled = pilot_home / lock["pilot"]["version"] / "sysml.library"
    library = home / "stdlib" / "sysml.library"
    if library.exists():
        if verify_library_dir(library):
            raise InstallError(f"a different standard library exists at {library}; remove it first")
    else:
        library.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(bundled, library)
    problems = verify_library_dir(library)
    if problems:
        raise InstallError(f"standard library at {library} does not verify: {problems}")

    check = toolchain.check(parser=parser_dir, library=lib_release, antlr_runtime=runtime, environ=env)
    if not check["consistent"]:
        raise InstallError("installed components are not one release line: " + "; ".join(check["problems"]))
    record = {
        "$comment": "Toolchain installed by toolchain/install.py from the pinned release definition.",
        "release": release, "installedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "definition": "toolchain/release.json",
        "parserRoot": str(parser_dir), "parser": parser_info,
        "pilotHome": str(pilot_home), "pilot": {"version": lock["pilot"]["version"], "tag": lock["pilot"]["tag"],
                                                "commit": lock["pilot"]["commit"],
                                                "distributionSha256": installed["distributionSha256"],
                                                "jarSha256": installed["jarSha256"]},
        "standardLibrary": {"release": lib_release, "path": str(library),
                            "treeSha256": installed["libraryTreeSha256"], "fileCount": installed["libraryFileCount"]},
        "antlrRuntime": runtime,
    }
    (home / "installed.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    log(f"toolchain {release} installed: Pilot {lock['pilot']['version']}, parser {parser_info['name']} "
        f"({parser_info['reproducibility']}), library {lib_release} ({installed['libraryFileCount']} files) -> {home}")
    return record


def verify(prefix: Path, log=print) -> list[dict]:
    """Installed toolchain against its definition. Returns [{check, ok, detail}]."""
    sys.path.insert(0, str(REPO / "validation"))
    from sysmlval import env as envmod
    from sysmlval.pilot import installation_mismatch

    home = prefix.resolve()
    rows = []
    add = lambda name, ok, detail="": rows.append({"check": name, "ok": bool(ok), "detail": detail})  # noqa: E731
    problems = toolchain.check_definitions()
    add("release definitions coherent (Pilot, parser, library of one release line)", not problems, "; ".join(problems))
    saved = dict(os.environ)
    os.environ.update(SYSML_VALIDATOR_PATH=str(home / "parser"), SYSML_PILOT_HOME=str(home / "pilot"))
    try:
        root = envmod.locate_validator()
        pp = toolchain.verify_parser(root) if root else ["parser not installed"]
        add(f"ANTLR parser of {toolchain.release()}: every artifact hash", not pp, f"{root}; " + "; ".join(pp[:3]))
        lock = envmod.load_lock()
        paths = envmod.pilot_paths(lock)
        inst = toolchain.load_json(paths["installed"]) if paths["installed"].is_file() else None
        problem = installation_mismatch(lock, inst) if inst else "Pilot not installed"
        if inst and not problem and toolchain.sha256_file(paths["jar"]) != inst["jarSha256"]:
            problem = "installed jar modified"
        add(f"Pilot {lock['pilot']['version']}: distribution and jar as pinned", not problem,
            problem or f"jar {inst['jarSha256'][:16]}")
        lib = envmod.verify_library(paths["library"], lock)
        add(f"Pilot standard library {lib['release']}: manifest", lib["ok"],
            f"{lib['fileCount']}/{lib['expectedFileCount']} files")
        tc = envmod.toolchain_check(root)
        add("Pilot, parser and ANTLR runtime belong to one release line", tc["consistent"], "; ".join(tc["problems"]))
        lp = verify_library_dir(home / "stdlib" / "sysml.library")
        add(f"viewer standard library {toolchain.library_release()}: manifest", not lp, "; ".join(lp))
    finally:
        os.environ.clear()
        os.environ.update(saved)
    for r in rows:
        log(f"{'PASS' if r['ok'] else 'FAIL'}  {r['check']}{(' — ' + r['detail']) if r['detail'] else ''}")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="install.py", description=__doc__.splitlines()[0])
    ap.add_argument("action", nargs="?", choices=["install", "verify"], default="install")
    ap.add_argument("--prefix", type=Path, default=toolchain.install_home())
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.action == "verify":
            rows = verify(args.prefix)
            print(f"toolchain {toolchain.release()}: {sum(r['ok'] for r in rows)}/{len(rows)} checks passed")
            return 0 if all(r["ok"] for r in rows) else 1
        install(args.prefix, args.offline)
        return 0
    except (InstallError, toolchain.ToolchainError) as e:
        print(f"INSTALL ERROR: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
