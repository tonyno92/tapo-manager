from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Signal


class WorkerSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    log = Signal(str)
    finished = Signal()


class AsyncTaskWorker(QRunnable):
    """Esegue qualsiasi callable bloccante su QThreadPool emettendo segnali Qt."""

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            res = self.fn(*self.args, **self.kwargs)
            self.signals.result.emit(res)
        except Exception as exc:
            detail = f"{exc}\n{traceback.format_exc(limit=2)}"
            self.signals.error.emit(str(exc))
            self.signals.log.emit(f"Errore worker: {detail.strip()}")
        finally:
            self.signals.finished.emit()
