import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class _TaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = _TaskSignals()

    def run(self) -> None:
        try:
            result = self._fn()
            self.signals.finished.emit(result)
        except Exception:
            msg = f"后台任务失败:\n{traceback.format_exc()}"
            self.signals.error.emit(msg)


class WorkerRunner(QObject):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()

    def run(self, fn: Callable[[], Any]) -> None:
        task = _Runnable(fn)
        task.signals.finished.connect(self._on_finished)
        task.signals.error.connect(self._on_error)
        self._pool.start(task)

    @Slot(object)
    def _on_finished(self, result: object) -> None:
        self.finished.emit(result)

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self.error.emit(message)
