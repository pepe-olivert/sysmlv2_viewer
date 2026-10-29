"""Install the pinned Pilot Implementation jar + library and compile the runner."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import env as envmod


class InstallError(RuntimeError):
    pass


def _decompress_zst(data: bytes) -> bytes:
    try:
        import zstandard

        return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read()
    except ImportError:
        zstd = shutil.which("zstd")
        if not zstd:
            raise InstallError("Need the Python 'zstandard' package or the 'zstd' CLI to unpack the .conda archive.")
        return subprocess.run([zstd, "-dc"], input=data, capture_output=True, check=True).stdout


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=600) as resp, tmp.open("wb") as fh:
        shutil.copyfileobj(resp, fh)
    tmp.replace(dest)


def install(from_file: Optional[Path] = None, offline: bool = False, force: bool = False, log=print) -> dict:
    lock = envmod.load_lock()
    dist = lock["pilot"]["distribution"]
    paths = envmod.pilot_paths(lock)
    home: Path = paths["home"]

    if paths["jar"].is_file() and paths["library"].is_dir() and not force:
        log(f"Pilot {lock['pilot']['version']} already extracted in {home}")
    else:
        archive = Path(from_file) if from_file else envmod.toolchain.install_home() / "downloads" / dist["filename"]
        if not archive.is_file():
            if offline or from_file:
                raise InstallError(f"Distribution archive not found: {archive}. Download {dist['url']} and pass --from-file.")
            log(f"Downloading {dist['url']} ...")
            _download(dist["url"], archive)
        digest = envmod.sha256_file(archive)
        if digest != dist["sha256"]:
            raise InstallError(f"SHA-256 mismatch for {archive.name}: {digest} != pinned {dist['sha256']}")
        log(f"Verified {archive.name} sha256={digest}")

        with zipfile.ZipFile(archive) as zf:
            pkg = [n for n in zf.namelist() if n.startswith("pkg-") and n.endswith(".tar.zst")]
            if len(pkg) != 1:
                raise InstallError("Unexpected .conda layout (no pkg-*.tar.zst member).")
            tar_bytes = _decompress_zst(zf.read(pkg[0]))

        home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=home) as tmpd:
            tmp = Path(tmpd)
            jar_member, lib_member = dist["jarMember"], dist["libraryMember"].rstrip("/") + "/"
            with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tf:
                for m in tf.getmembers():
                    if not m.isfile():
                        continue
                    if m.name != jar_member and not m.name.startswith(lib_member):
                        continue
                    target = (tmp / m.name).resolve()
                    if tmp.resolve() not in target.parents:
                        raise InstallError(f"Refusing unsafe archive member {m.name}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with tf.extractfile(m) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
            if paths["library"].exists():
                shutil.rmtree(paths["library"])
            shutil.move(str(tmp / dist["libraryMember"]), str(paths["library"]))
            shutil.move(str(tmp / jar_member), str(paths["jar"]))
        log(f"Extracted jar and standard library to {home}")

    # a lock may also pin the extracted jar itself (2026-08 does; the 2024-04.1 lock pins the archive only)
    if dist.get("jarSha256") and envmod.sha256_file(paths["jar"]) != dist["jarSha256"]:
        raise InstallError(f"SHA-256 mismatch for {paths['jar'].name}: does not match the jar pinned by the lock")
    lib = envmod.verify_library(paths["library"], lock)
    if not lib["ok"]:
        raise InstallError(f"Bundled library does not match the pinned manifest: {json.dumps(lib, indent=2)}")
    log(f"Standard library verified: {lib['fileCount']} files match release {lib['release']} ({lib['commit'][:7]})")

    compiled = compile_runner(lock, paths, log=log)
    record = {
        "installedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pilotVersion": lock["pilot"]["version"],
        "distributionSha256": dist["sha256"],
        "jarSha256": envmod.sha256_file(paths["jar"]),
        "libraryTreeSha256": lib["treeSha256"],
        "libraryFileCount": lib["fileCount"],
        **compiled,
    }
    paths["installed"].write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def compile_runner(lock: dict, paths: dict, log=print) -> dict:
    java = envmod.find_java()
    javac = envmod.find_javac(java)
    if not javac:
        raise InstallError("javac not found (install a JDK >= 11 or set JAVA_HOME / SYSML_JAVA).")
    classes: Path = paths["classes"]
    if classes.exists():
        shutil.rmtree(classes)
    classes.mkdir(parents=True)
    cmd = [javac, "--release", str(lock["java"]["compileRelease"]), "-encoding", "UTF-8",
           "-cp", str(paths["jar"]), "-d", str(classes), str(envmod.runner_source(lock))]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise InstallError("Compiling the runner failed:\n" + proc.stderr)
    log(f"Compiled {lock['runner']['mainClass']} with {envmod.java_version(javac) or javac}")
    return {"runnerSourceSha256": envmod.sha256_file(envmod.runner_source(lock)), "javac": envmod.java_version(javac)}


def ensure_runner_current(log=print) -> Optional[str]:
    """Recompile the runner if its source changed since installation. Returns an error string or None."""
    lock = envmod.load_lock()
    paths = envmod.pilot_paths(lock)
    if not paths["installed"].is_file():
        return None
    record = json.loads(paths["installed"].read_text(encoding="utf-8"))
    if record.get("runnerSourceSha256") == envmod.sha256_file(envmod.runner_source(lock)):
        return None
    try:
        record.update(compile_runner(lock, paths, log=log))
    except InstallError as e:
        return str(e)
    paths["installed"].write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return None
