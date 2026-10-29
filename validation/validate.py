#!/usr/bin/env python3
"""Official SysML v2 Pilot validation and ANTLR syntax validation of SysML v2 files.

    python validation/validate.py setup [--from-file X.conda] [--offline] [--force]
    python validation/validate.py env
    python validation/validate.py pilot FILE... [--json OUT]     # official Pilot validation (all files together)
    python validation/validate.py antlr FILE... [--json OUT]     # ANTLR syntax validation (each file independently)

The toolchain is the pinned release line of toolchain/release.json. A Pilot, parser or runtime that does not belong
to it is a TOOL_ERROR (TOOLCHAIN_MISMATCH).

Exit codes (pilot): 0 VALID, 1 INVALID, 2 VALIDATION_NOT_COMPLETED, 3 TOOL_ERROR.
Exit codes (antlr): 0 ACCEPT, 1 REJECT, 3 TOOL_ERROR.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sysmlval import antlr as antlrmod  # noqa: E402
from sysmlval import env as envmod  # noqa: E402
from sysmlval import pilot as pilotmod  # noqa: E402
from sysmlval.install import InstallError, install  # noqa: E402


def _write(path: Path | None, text: str) -> None:
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _files(args) -> list:
    files = [Path(f) for f in args.files]
    if not files:
        sys.exit("no input files")
    return files


def cmd_setup(args) -> int:
    try:
        install(from_file=args.from_file, offline=args.offline, force=args.force)
    except InstallError as e:
        print(f"TOOL_ERROR: {e}", file=sys.stderr)
        return 3
    print(json.dumps(envmod.environment(), indent=2))
    return 0


def cmd_env(args) -> int:
    print(json.dumps(envmod.environment(envmod.locate_validator(args.validator)), indent=2))
    return 0


def cmd_pilot(args) -> int:
    res = pilotmod.run_pilot(_files(args))
    res["environment"] = envmod.environment(envmod.locate_validator(args.validator))
    text = json.dumps(res, indent=2) + "\n"
    _write(args.json, text)
    if not args.json:
        print(text)
    print(f"Pilot: {res['status']} — {res['reason']}", file=sys.stderr)
    return pilotmod.EXIT_CODES[res["status"]]


def cmd_antlr(args) -> int:
    res = antlrmod.run_antlr(_files(args), validator=args.validator)
    text = json.dumps(res, indent=2) + "\n"
    _write(args.json, text)
    if not args.json:
        print(text)
    print(f"ANTLR: {res['status']} — {res['reason']}", file=sys.stderr)
    return {antlrmod.ACCEPT: 0, antlrmod.REJECT: 1, antlrmod.TOOL_ERROR: 3}[res["status"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--validator", help=f"python root of the generated ANTLR parser (default: ${envmod.VALIDATOR_ENV} "
                                        f"or the installed toolchain)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup", help="download, verify and install the pinned Pilot Implementation")
    p.add_argument("--from-file", type=Path, help="use an already downloaded .conda archive (offline)")
    p.add_argument("--offline", action="store_true", help="never download")
    p.add_argument("--force", action="store_true", help="re-extract even if installed")
    p.set_defaults(func=cmd_setup)

    sub.add_parser("env", help="print the tool environment and fingerprint").set_defaults(func=cmd_env)

    for name, func in (("pilot", cmd_pilot), ("antlr", cmd_antlr)):
        p = sub.add_parser(name)
        p.add_argument("files", nargs="+")
        p.add_argument("--json", type=Path)
        p.set_defaults(func=func)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except envmod.toolchain.ToolchainError as e:
        print(f"TOOL_ERROR: TOOLCHAIN_MISMATCH: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
