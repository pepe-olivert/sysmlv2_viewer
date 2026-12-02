"""Official Pilot validation in the viewer (official.py, GET /api/validation/pilot): kept separate from the IR, keyed
by the model files, never reported as success when it did not run or failed."""

import json
import shutil
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from backend_support import FIXTURES, MODEL_DIR
from sysml_ir.config import load_config
from sysml_ir.official import NOT_RUN, OfficialValidation, run_official
from sysml_ir.server import ModelService, make_handler, pilot_installation


def _pilot_installed() -> bool:
    return pilot_installation()["ok"]


requires_pilot = pytest.mark.skipif(not _pilot_installed(), reason="Pilot not installed (run the tests in the backend image)")


class Model:
    def __init__(self, files):
        self.files, self.version = list(files), 0

    def fingerprint(self):
        return (tuple(map(str, self.files)), self.version)


def wait_done(ov: OfficialValidation, timeout=600):
    deadline = time.monotonic() + timeout
    while True:
        st = ov.status(start=False)
        if st["state"] != "running":
            return st
        assert time.monotonic() < deadline
        ov.wait(1)


def test_runs_once_per_model_version_and_reports_staleness(tmp_path):
    calls, gate = [], threading.Event()

    def runner(files, root):
        calls.append(list(files))
        gate.wait(5)
        return {"tool": "pilot", "status": "VALID", "reason": "ok", "files": []}

    m = Model([tmp_path / "a.sysml"])
    ov = OfficialValidation(lambda: m.files, m.fingerprint, lambda: tmp_path, runner)
    first = ov.status()
    assert first["state"] == "running" and first["result"] is None and not first["current"]
    assert ov.status()["state"] == "running"   # no second run while one is going on
    gate.set()
    done = wait_done(ov)
    assert done["state"] == "done" and done["current"] and done["result"]["status"] == "VALID"
    assert len(calls) == 1
    assert ov.status()["state"] == "done" and len(calls) == 1   # unchanged model: cached
    m.version += 1                                               # a model file changed
    stale = ov.status()
    assert stale["stale"] and not stale["current"] and stale["state"] == "running"
    assert wait_done(ov)["current"] and len(calls) == 2
    ov.status(refresh=True)                                      # explicit re-run
    assert wait_done(ov)["current"] and len(calls) == 3


def test_failures_are_reported_never_as_valid(tmp_path):
    def broken(files, root):
        raise RuntimeError("no jvm")

    m = Model([tmp_path / "a.sysml"])
    ov = OfficialValidation(lambda: m.files, m.fingerprint, lambda: tmp_path, broken)
    ov.status()
    done = wait_done(ov)  # an exception in the runner thread must not leave the state 'running' forever
    assert done["state"] == "done" and done["current"]
    assert done["result"]["status"] == "TOOL_ERROR" and "no jvm" in done["result"]["reason"]


def test_without_model_files_the_pilot_is_not_run(tmp_path):
    r = run_official([], tmp_path)
    assert r["status"] == NOT_RUN and r["reason"].startswith("NO_MODEL_FILES")


def test_unusable_validation_package_is_a_tool_error(tmp_path, monkeypatch):
    import sysml_ir.official as official

    def unusable():
        raise ImportError("sysmlval missing")

    monkeypatch.setattr(official, "_pilot_module", unusable)
    r = run_official([tmp_path / "a.sysml"], tmp_path)
    assert r["status"] == "TOOL_ERROR" and "VALIDATION_UNAVAILABLE" in r["reason"]


@pytest.fixture()
def api(adapter, tmp_path):
    model_dir = tmp_path / "model"
    shutil.copytree(MODEL_DIR, model_dir)
    service = ModelService(load_config(model_dir=str(model_dir)), adapter)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service, tmp_path / "dist"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(path):
        with urllib.request.urlopen(base + path, timeout=300) as resp:
            return json.loads(resp.read())

    def poll():
        deadline = time.monotonic() + 600
        while True:
            st = get("/api/validation/pilot")
            if st["state"] != "running" and st["current"]:
                return st
            assert time.monotonic() < deadline
            time.sleep(1)

    yield get, poll, model_dir
    httpd.shutdown()
    httpd.server_close()


@requires_pilot
def test_endpoint_runs_the_pilot_on_the_model_and_follows_edits(api):
    get, poll, model_dir = api
    st = poll()
    r = st["result"]
    assert r["status"] == "VALID", r["reason"]
    assert [f["path"] for f in r["files"]] == sorted(p.name for p in model_dir.glob("*.sysml"))
    assert r["pilot"]["version"] == "0.62.0" and r["standardLibrary"] == "2026-08"
    # the IR diagnostics stay separate: the endpoint never changes the model
    assert "pilot" not in json.dumps(get("/api/model")["diagnostics"]).lower()
    # a semantic error introduced into a model file: the ANTLR parse stays clean, the Pilot reports it
    f = model_dir / "03_Structure.sysml"
    f.write_text(f.read_text(encoding="utf-8").replace("port output : MeasurementOutPort;", "port output : Display;"),
                 encoding="utf-8")
    assert get("/api/model?refresh=1")["summary"]["parseErrors"] == 0
    r = poll()["result"]
    assert r["status"] == "INVALID"
    errors = [(f["path"], i["constraint"]) for f in r["files"] for i in f["issues"] if i["severity"] == "ERROR"]
    assert ("03_Structure.sysml", "validatePortUsageType") in errors


@requires_pilot
def test_endpoint_reports_syntax_errors_in_both_layers(api):
    get, poll, model_dir = api
    (model_dir / "99_Broken.sysml").write_text("package Broken { part def A { attribute x : ; } }\n", encoding="utf-8")
    ir = get("/api/model?refresh=1")
    assert [d["file"] for d in ir["diagnostics"] if d["code"] == "PARSE_ERROR"] == ["99_Broken.sysml"]
    r = poll()["result"]
    assert r["status"] == "INVALID" and r["counts"]["errorsByCategory"]["SYNTAX"] >= 1


@requires_pilot
def test_deep_health_checks_the_pilot_installation(adapter, monkeypatch, tmp_path):
    service = ModelService(load_config(model_dir=str(FIXTURES / "multi")), adapter)
    assert service.health()["pilot"]["ok"]
    monkeypatch.setenv("SYSML_PILOT_HOME", str(tmp_path / "nowhere"))
    health = service.health()
    assert health["ok"] is False and health["pilot"]["ok"] is False and health["pilot"]["problems"]
