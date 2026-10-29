"""Official validation of the loaded model with the SysML v2 Pilot Implementation.

The viewer's own pipeline parses each file with the generated ANTLR parser and resolves names with its extractor;
neither is the official validator. This module runs the pinned Pilot Implementation (validation/sysmlval, the same
runner as ``python validation/validate.py pilot``) on all discovered model files together and keeps its result
separate from the IR diagnostics:

* a run takes tens of seconds (JVM start, standard library), so it runs in a background thread; the API reports
  ``state`` = ``running`` until it completes;
* a result belongs to one model fingerprint (paths, sizes, mtimes of the model files). After a model change the
  previous result is reported as ``stale`` while a new run is started;
* the Pilot result statuses are VALID, INVALID, VALIDATION_NOT_COMPLETED and TOOL_ERROR (sysmlval/pilot.py). Any
  infrastructure problem (Java, jar, library, runner) is a TOOL_ERROR, never a VALID result. A model without files
  is NOT_RUN.
"""

from __future__ import annotations

import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .config import VIEWER_ROOT

VALIDATION_DIR = VIEWER_ROOT / "validation"
NOT_RUN = "NOT_RUN"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pilot_module():
    if str(VALIDATION_DIR) not in sys.path:
        sys.path.insert(0, str(VALIDATION_DIR))
    from sysmlval import pilot

    return pilot


def run_official(files: list[Path], root: Path, timeout: float = 600.0) -> dict:
    """One Pilot run over ``files`` (paths in the result relative to ``root``). Never raises."""
    if not files:
        return {"tool": "pilot", "status": NOT_RUN, "reason": "NO_MODEL_FILES: no .sysml files in the model directory",
                "files": [], "counts": {"errors": 0, "warnings": 0, "infos": 0}}
    try:
        pilot = _pilot_module()
        result = pilot.run_pilot(files, timeout=timeout, root=root)
        lock = pilot.envmod.load_lock()
        result["pilot"] = {k: lock["pilot"][k] for k in ("name", "version", "tag", "commit")}
        result["standardLibrary"] = lock["standardLibrary"]["release"]
        return result
    except Exception as exc:  # an unusable validation package is an infrastructure failure, reported as such
        return {"tool": "pilot", "status": "TOOL_ERROR", "reason": f"VALIDATION_UNAVAILABLE: {exc}",
                "stderrTail": traceback.format_exc(limit=5).splitlines()[-10:]}


class OfficialValidation:
    """Background Pilot runs keyed by the model fingerprint."""

    def __init__(self, files: Callable[[], list[Path]], fingerprint: Callable[[], tuple], root: Callable[[], Path],
                 runner: Callable[[list[Path], Path], dict] = run_official):
        self._files, self._fingerprint, self._root, self._runner = files, fingerprint, root, runner
        self._lock = threading.Lock()
        self._result: Optional[dict] = None
        self._result_fp: Optional[tuple] = None
        self._running_fp: Optional[tuple] = None
        self._started: Optional[str] = None
        self._finished: Optional[str] = None
        self._thread: Optional[threading.Thread] = None

    def _run(self, fp: tuple, files: list[Path], root: Path) -> None:
        try:
            result = self._runner(files, root)
        except Exception as exc:  # the run failed: an infrastructure error, reported as such (never VALID)
            result = {"tool": "pilot", "status": "TOOL_ERROR", "reason": f"VALIDATION_FAILED: {exc}"}
        with self._lock:
            self._result, self._result_fp, self._finished = result, fp, _now()
            if self._running_fp == fp:
                self._running_fp = None

    def _start(self, fp: tuple) -> None:
        self._running_fp, self._started = fp, _now()
        self._thread = threading.Thread(target=self._run, args=(fp, list(self._files()), self._root()), daemon=True,
                                        name="pilot-validation")
        self._thread.start()

    def status(self, refresh: bool = False, start: bool = True) -> dict:
        """Current state; starts a run when the model changed (or on ``refresh``) and none is running for it."""
        fp = self._fingerprint()
        with self._lock:
            current = self._result is not None and self._result_fp == fp
            if start and self._running_fp is None and (refresh or not current):
                self._start(fp)
            running = self._running_fp is not None
            return {
                "engine": "pilot",
                "state": "running" if running else ("done" if self._result is not None else "idle"),
                "current": current,
                "stale": self._result is not None and self._result_fp != fp,
                "startedAt": self._started,
                "finishedAt": self._finished,
                "result": self._result,
            }

    def wait(self, timeout: Optional[float] = None) -> None:
        """Block until the running validation (if any) has finished (CLI and tests)."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
