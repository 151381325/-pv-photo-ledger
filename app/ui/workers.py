import contextlib
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _TaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = _TaskSignals()
        self.setAutoDelete(False)  # keep alive until we clean up

    def run(self) -> None:
        try:
            result = self._fn()
            self.signals.finished.emit(result)
        except Exception as exc:
            msg = f"后台任务失败: {exc}"
            self.signals.error.emit(msg)


class WorkerRunner(QObject):
    """Runs callables on the global thread pool.

    Per-task *on_finished* / *on_error* are connected before start
    and disconnected after first fire so old callbacks never leak.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()

    def run(
        self,
        fn: Callable[[], Any],
        on_finished: Callable[[object], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        task = _Runnable(fn)

        def _cleanup() -> None:
            """Disconnect all handlers and allow GC."""
            with contextlib.suppress(RuntimeError):
                task.signals.finished.disconnect()
            with contextlib.suppress(RuntimeError):
                task.signals.error.disconnect()

        def _on_fin(result: object) -> None:
            if on_finished is not None:
                on_finished(result)
            _cleanup()

        def _on_err(msg: str) -> None:
            if on_error is not None:
                on_error(msg)
            _cleanup()

        task.signals.finished.connect(_on_fin)
        task.signals.error.connect(_on_err)
        self._pool.start(task)
