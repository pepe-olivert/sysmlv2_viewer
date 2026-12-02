"""The viewer uses the parser and standard library of the pinned toolchain release, never a mix, and its library
cache can never serve entries of another parser, extractor or library."""

import json
import pickle
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from backend_support import BACKEND, library_release, parser_release, requires_library
from sysml_ir.config import load_config, toolchain_check, toolchain_module
from sysml_ir.server import ModelService
from sysml_ir.stdlib import ENV_LIBRARY_RELEASE, ENV_SEED_INDEX, _code_fingerprint, load_standard_library

FILES = ("Kernel Libraries/Kernel Data Type Library/ScalarValues.kerml", "Kernel Libraries/Kernel Semantic Library/Base.kerml")


def test_viewer_follows_the_pinned_toolchain(adapter):
    cfg = load_config()
    tc = toolchain_module(cfg.toolchain)
    release = tc.release()
    assert parser_release(adapter) == release
    assert library_release() == tc.library_release()
    check = toolchain_check(cfg, adapter.python_root)
    assert check["consistent"], check["problems"]


def test_wrong_library_release_is_a_toolchain_mismatch(adapter, monkeypatch):
    other = {"2026-08": "2024-04", "2024-04": "2026-08"}[library_release()]
    monkeypatch.setenv(ENV_LIBRARY_RELEASE, other)
    check = toolchain_check(load_config(), adapter.python_root)
    assert not check["consistent"] and f"standard library {other} selected" in check["problems"][0]


def test_cli_refuses_a_mixed_toolchain(monkeypatch):
    other = {"2026-08": "2024-04", "2024-04": "2026-08"}[library_release()]
    env = dict(__import__("os").environ, **{ENV_LIBRARY_RELEASE: other})
    r = subprocess.run([sys.executable, "-B", "-m", "sysml_ir", "report"], cwd=BACKEND, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 3 and "TOOLCHAIN_MISMATCH" in r.stderr


@requires_library
def test_deep_health_is_503_for_a_mixed_toolchain(adapter, monkeypatch):
    from http.server import ThreadingHTTPServer
    import threading

    from sysml_ir.server import make_handler

    other = {"2026-08": "2024-04", "2024-04": "2026-08"}[library_release()]
    monkeypatch.setenv(ENV_LIBRARY_RELEASE, other)
    service = ModelService(load_config(), adapter)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/api/health?deep=1", timeout=300)
        body = json.loads(e.value.read())
        assert e.value.code == 503 and body["ok"] is False and not body["toolchain"]["consistent"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _small_library(tmp_path):
    src = load_config().standard_library.path
    dest = tmp_path / "lib"
    for rel in FILES:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src / rel, dest / rel)
    return dest


@requires_library
def test_cache_entries_of_another_parser_or_corrupt_entries_are_never_used(adapter, tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_SEED_INDEX, raising=False)
    cfg = load_config(library_path=str(_small_library(tmp_path))).standard_library
    cfg.cache_dir = tmp_path / "volume"
    first = load_standard_library(cfg, adapter)
    assert first.info["cacheHits"] == 0 and first.info["parseErrors"] == 0
    fp = _code_fingerprint(adapter)
    entries = sorted(cfg.cache_dir.glob("*.pickle"))
    assert len(entries) == 2 and all(e.name.endswith(f"-{fp}.pickle") for e in entries)
    # a volume written by another parser/extractor: same library content hash, other code fingerprint
    for e in entries:
        e.rename(e.with_name(e.name.replace(fp, "0123456789abcdef")))
    again = load_standard_library(cfg, adapter)
    assert again.info["cacheHits"] == 0 and len(again.elements) == len(first.elements)
    # a corrupt entry with the right name is re-parsed, not trusted
    for e in cfg.cache_dir.glob(f"*-{fp}.pickle"):
        e.write_bytes(b"not a pickle")
    third = load_standard_library(cfg, adapter)
    assert third.info["cacheHits"] == 0 and len(third.elements) == len(first.elements)
    assert pickle.loads(next(cfg.cache_dir.glob(f"*-{fp}.pickle")).read_bytes())  # rewritten, valid again


@requires_library
def test_library_of_another_release_is_flagged(adapter, tmp_path):
    """A stale library directory (e.g. the 2024-04 files left at the path of the configured release) is reported as
    modified; the health check requires status 'loaded'."""
    lib = _small_library(tmp_path)
    with (lib / FILES[0]).open("a", encoding="utf-8") as fh:
        fh.write("\n// other release\n")
    load = load_standard_library(load_config(library_path=str(lib)).standard_library, adapter)
    assert load.info["status"] == "loaded-modified"
    assert any(d.code == "STANDARD_LIBRARY_MODIFIED" for d in load.diagnostics)
