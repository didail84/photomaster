"""Travaux en tâche de fond (analyse, doublons, export, rapports)."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QThread, Signal

from .. import pipeline


class AnalysisWorker(QThread):
    progress = Signal(str, int, int)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, lib, scan=True, parent=None, only=None):
        super().__init__(parent)
        self.lib = lib
        self.scan = scan
        self.only = only
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            cancel = lambda: self._cancel  # noqa: E731
            emit = lambda s, a, b: self.progress.emit(s, a, b)  # noqa: E731
            if self.only == "retag":
                res = {"retag": pipeline.retag(self.lib, emit, cancel, force=True)}
            elif self.only == "faces":
                res = {"faces": pipeline.run_faces(self.lib, emit, cancel)}
            else:
                res = pipeline.run_all(self.lib, emit, cancel, scan=self.scan)
            res["cancelled"] = self._cancel
            self.finished_ok.emit(res)
        except Exception:
            self.failed.emit(traceback.format_exc())
        finally:
            self.lib.db.close()


class FuncWorker(QThread):
    """Exécute une fonction quelconque ; elle reçoit progress(stage, a, b) et cancel()."""
    progress = Signal(str, int, int)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, lib=None, parent=None, **kwargs):
        super().__init__(parent)
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.lib = lib
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            res = self.fn(*self.args, progress=lambda s, a, b: self.progress.emit(s, a, b),
                          cancel=lambda: self._cancel, **self.kwargs)
            self.finished_ok.emit(res)
        except Exception:
            self.failed.emit(traceback.format_exc())
        finally:
            if self.lib is not None:
                self.lib.db.close()
