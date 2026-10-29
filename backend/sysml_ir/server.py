"""Minimal local HTTP server (standard library only).

Endpoints
    GET /api/model[?refresh=1]   intermediate representation (rebuilt when model files change): ANTLR parse
                                 diagnostics and the viewer's extraction/resolution diagnostics
    GET /api/source?file=<path>  source text of ONE discovered model or standard library file (whitelisted)
    GET /api/validation/pilot[?refresh=1]
                                 official validation of all model files with the pinned SysML v2 Pilot Implementation
                                 (official.py): started in the background when the model changed (or on refresh);
                                 state running|done, the Pilot result (VALID, INVALID, VALIDATION_NOT_COMPLETED,
                                 TOOL_ERROR; NOT_RUN without model files) and whether it belongs to the current files
    GET /api/health[?deep=1]     liveness; with deep=1 the model is built (or taken from the cache), the parser,
                                 standard library and toolchain release are reported and the Pilot installation is
                                 checked, 503 if the model cannot be built, the parser and library do not belong to the
                                 pinned toolchain release or the Pilot is not installed as pinned
    GET /*                       built frontend (frontend/dist), if present

Filesystem access is limited to (a) the .sysml files discovered in the configured model directory and the
.kerml/.sysml files of the configured standard library, served only through /api/source by exact relative path
match, and (b) static files inside frontend/dist. Nothing is written except the standard library parse cache.
"""

from __future__ import annotations

import json
import mimetypes
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from .config import VIEWER_ROOT, ViewerConfig, toolchain_check
from .official import VALIDATION_DIR, OfficialValidation
from .pipeline import build_ir, discover
from .stdlib import LIBRARY_PREFIX, discover_library
from .validator_adapter import SysMLv2ParserAdapter

DIST_DIR = VIEWER_ROOT / "frontend" / "dist"


def pilot_installation() -> dict:
    """Is the pinned Pilot installed (jar, library, compiled runner, installation record matching the lock)?"""
    try:
        from .official import _pilot_module

        pilot = _pilot_module()
        env = pilot.envmod
        lock = env.load_lock()
        paths = env.pilot_paths(lock)
        problems = [f"{k} missing" for k in ("jar", "library", "classes", "installed") if not paths[k].exists()]
        if not problems:
            mismatch = pilot.installation_mismatch(lock, json.loads(paths["installed"].read_text(encoding="utf-8")))
            if mismatch:
                problems.append(mismatch)
        if not env.find_java():
            problems.append("java not found")
        return {"ok": not problems, "version": lock["pilot"]["version"], "tag": lock["pilot"]["tag"],
                "problems": problems}
    except Exception as exc:
        return {"ok": False, "version": None, "tag": None, "problems": [f"validation package unusable: {exc}"]}


class ModelService:
    def __init__(self, config: ViewerConfig, adapter: Optional[SysMLv2ParserAdapter] = None,
                 official: Optional[OfficialValidation] = None):
        self.config = config
        self.adapter = adapter or SysMLv2ParserAdapter(config.validator_path, search_from=config.base_dir)
        self._lock = threading.Lock()
        self._ir: Optional[dict] = None
        self._fingerprint: Optional[tuple] = None
        self.official = official or OfficialValidation(lambda: list(self.files().values()), self.fingerprint,
                                                       lambda: self.config.model_dir)

    def files(self) -> dict[str, Path]:
        md = self.config.model_dir
        return {p.relative_to(md).as_posix(): p for p in discover(md, self.config.include_suffixes, self.config.exclude_dirs)}

    def fingerprint(self) -> tuple:
        items = []
        paths = list(self.files().values())
        cat = self.config.requirements_catalog
        if cat:
            paths.append((self.config.base_dir / cat["path"]).resolve())
        for p in paths:
            try:
                st = p.stat()
                items.append((str(p), st.st_mtime_ns, st.st_size))
            except OSError:
                items.append((str(p), None, None))
        return tuple(items)

    def model(self, refresh: bool = False) -> dict:
        with self._lock:
            fp = self.fingerprint()
            if refresh or self._ir is None or fp != self._fingerprint:
                self._ir = build_ir(self.config, self.adapter)
                self._fingerprint = fp
            return self._ir

    def health(self) -> dict:
        """Readiness: the model builds with the configured parser and library, both belong to the pinned toolchain
        release, and the Pilot is installed as pinned (an invalid model is still healthy; a broken toolchain is not)."""
        ir = self.model()
        libs = ir.get("libraries") or [{}]
        tc = toolchain_check(self.config, self.adapter.python_root)
        toolchain = None if tc is None else {k: tc.get(k) for k in ("release", "consistent", "problems")}
        pilot = pilot_installation()
        return {"ok": (tc is None or tc["consistent"]) and pilot["ok"], "toolchain": toolchain,
                "parser": ir["generator"]["parser"], "pilot": pilot,
                "library": {k: libs[0].get(k) for k in ("release", "commit", "status", "verifiedFiles", "files")},
                "summary": {k: ir["summary"][k] for k in ("filesDiscovered", "filesParsedWithoutErrors", "elements",
                                                          "relationships", "relationshipsResolved",
                                                          "relationshipsUnresolved", "parseErrors")}}

    def library_files(self) -> dict[str, Path]:
        lib = self.config.standard_library
        if lib is None or lib.path is None or not lib.path.is_dir():
            return {}
        return {LIBRARY_PREFIX + rel: p for rel, p in discover_library(lib.path, lib.include).items()}

    def source(self, rel_path: str) -> Optional[dict]:
        """Only discovered model files and discovered standard library files are served (exact path match)."""
        path = self.files().get(rel_path)
        origin = "model"
        if path is None and rel_path.startswith(LIBRARY_PREFIX):
            path, origin = self.library_files().get(rel_path), "library"
        if path is None:
            return None
        return {"file": rel_path, "origin": origin, "text": path.read_text(encoding="utf-8")}


def make_handler(service: ModelService, dist_dir: Path = DIST_DIR):
    dist_root = dist_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "sysmlv2-viewer/0.1"

        def log_message(self, fmt, *args):  # quieter default logging
            pass

        def _json(self, status: int, payload) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if url.path == "/api/health":
                    if query.get("deep", ["0"])[0] not in ("1", "true"):
                        return self._json(200, {"ok": True})
                    try:
                        health = service.health()
                        return self._json(200 if health["ok"] else 503, health)
                    except Exception as exc:
                        return self._json(503, {"ok": False, "error": str(exc)})
                if url.path == "/api/model":
                    refresh = query.get("refresh", ["0"])[0] in ("1", "true")
                    return self._json(200, service.model(refresh))
                if url.path == "/api/source":
                    rel = query.get("file", [""])[0]
                    src = service.source(rel)
                    if src is None:
                        return self._json(404, {"error": "Not a model file", "file": rel})
                    return self._json(200, src)
                if url.path == "/api/validation/pilot":
                    refresh = query.get("refresh", ["0"])[0] in ("1", "true")
                    return self._json(200, service.official.status(refresh))
                if url.path.startswith("/api/"):
                    return self._json(404, {"error": "Unknown endpoint"})
                return self._static(url.path)
            except Exception as exc:  # report pipeline failures to the UI instead of crashing
                return self._json(500, {"error": str(exc), "trace": traceback.format_exc(limit=5)})

        def do_POST(self):  # noqa: N802
            # the API is read-only
            return self._json(404 if self.path.startswith("/api/") else 405, {"error": "Unknown endpoint"})

        def _static(self, path: str):
            if not dist_root.is_dir():
                return self._json(404, {"error": "Frontend not built. Run 'npm run build' in frontend/ "
                                                 "or use the Vite dev server."})
            rel = path.lstrip("/") or "index.html"
            target = (dist_root / rel).resolve()
            if not target.is_relative_to(dist_root) or not target.is_file():
                target = dist_root / "index.html"
            data = target.read_bytes()
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


def serve(config: ViewerConfig, host: str = "127.0.0.1", port: int = 8765) -> int:
    service = ModelService(config)
    service.official.status()  # start the first official validation in the background
    httpd = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"SysML v2 viewer: http://{host}:{port}  (model: {config.model_dir})")
    print(f"ANTLR parser: {service.adapter.python_root}")
    print(f"Pilot validation: {VALIDATION_DIR}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
