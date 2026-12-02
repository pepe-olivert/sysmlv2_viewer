"""Local API server: model endpoint, refresh and filesystem restrictions."""

import json
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from backend_support import FIXTURES, requires_library
from sysml_ir.config import load_config
from sysml_ir.server import ModelService, make_handler


@pytest.fixture()
def server(adapter, tmp_path):
    model_dir = tmp_path / "model"
    shutil.copytree(FIXTURES / "multi", model_dir)
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")
    service = ModelService(load_config(model_dir=str(model_dir)), adapter)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>viewer</html>", encoding="utf-8")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service, dist))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", model_dir
    httpd.shutdown()
    httpd.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def test_model_endpoint(server):
    base, _ = server
    status, body = get(base + "/api/model")
    assert status == 200
    ir = json.loads(body)
    assert ir["schemaVersion"] == "1.1.0" and ir["summary"]["filesDiscovered"] == 5


def test_model_is_rebuilt_after_file_change(server):
    base, model_dir = server
    _, body = get(base + "/api/model")
    assert "Lib::NewPart" not in body
    (model_dir / "a_library.sysml").write_text(
        (model_dir / "a_library.sysml").read_text(encoding="utf-8").replace("item def Fuel;", "item def Fuel; part def NewPart;"),
        encoding="utf-8")
    _, body = get(base + "/api/model?refresh=1")
    assert "Lib::NewPart" in body


def test_source_endpoint_only_serves_model_files(server):
    base, _ = server
    status, body = get(base + "/api/source?file=b_system.sysml")
    assert status == 200 and "part def Vehicle" in json.loads(body)["text"]
    for bad in ("../secret.txt", "%2E%2E/secret.txt", "/etc/passwd", "b_system.sysml/../../secret.txt", ""):
        status, body = get(base + "/api/source?file=" + bad)
        assert status == 404, bad
        assert "do not serve" not in body


def test_static_files_cannot_escape_dist(server):
    base, _ = server
    status, body = get(base + "/../secret.txt")
    assert "do not serve" not in body
    status, body = get(base + "/%2e%2e/secret.txt")
    assert "do not serve" not in body
    status, body = get(base + "/")
    assert status == 200 and "viewer" in body


def test_health_endpoint(server):
    base, _ = server
    status, body = get(base + "/api/health")
    assert status == 200 and json.loads(body) == {"ok": True}
    status, body = get(base + "/api/health?deep=1")
    deep = json.loads(body)
    assert status == 200 and deep["ok"] is True
    assert deep["summary"]["filesDiscovered"] == 5 and deep["parser"]["entryRule"] == "entryRuleRootNamespace"


def test_deep_health_reports_a_model_that_cannot_be_built(server, monkeypatch):
    base, _ = server

    def broken(self, refresh=False):
        raise RuntimeError("parser unavailable")

    monkeypatch.setattr(ModelService, "model", broken)
    status, body = get(base + "/api/health?deep=1")
    assert status == 503 and json.loads(body) == {"ok": False, "error": "parser unavailable"}
    status, _ = get(base + "/api/health")
    assert status == 200


def test_unknown_api_endpoint(server):
    base, _ = server
    status, _ = get(base + "/api/files")
    assert status == 404


@requires_library
def test_source_endpoint_serves_library_files_only_by_exact_path(server):
    base, _ = server
    ok = "sysml.library/Kernel%20Libraries/Kernel%20Data%20Type%20Library/ScalarValues.kerml"
    status, body = get(base + "/api/source?file=" + ok)
    assert status == 200 and json.loads(body)["origin"] == "library"
    assert "datatype Real specializes Complex" in json.loads(body)["text"]
    for bad in ("sysml.library/../../secret.txt", "sysml.library/Kernel%20Libraries/../../../secret.txt",
                "sysml.library/nope.kerml"):
        status, body = get(base + "/api/source?file=" + bad)
        assert status == 404 and "do not serve" not in body
