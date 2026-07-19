import contextlib
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _TaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[[], Any], signals: _TaskSignals) -> None:
        super().__init__()
        self._fn = fn
        self.signals = signals
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result = self._fn()
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.error.emit(f"后台任务失败: {exc}")


class WorkerRunner(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        self._active_tasks: set[_Runnable] = set()

    @property
    def active_task_count(self) -> int:
        return len(self._active_tasks)

    def run(
        self,
        fn: Callable[[], Any],
        on_finished: Callable[[object], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        signals = _TaskSignals()
        task = _Runnable(fn, signals)
        self._active_tasks.add(task)

        def _cleanup() -> None:
            with contextlib.suppress(RuntimeError):
                signals.finished.disconnect()
            with contextlib.suppress(RuntimeError):
                signals.error.disconnect()
            self._active_tasks.discard(task)

        def _on_fin(result: object) -> None:
            try:
                try:
                    if on_finished is not None:
                        on_finished(result)
                except Exception as exc:
                    try:
                        if on_error is not None:
                            on_error(f"界面更新失败: {exc}")
                    except Exception:
                        pass  # on_error itself must not escape
            finally:
                _cleanup()

        def _on_err(msg: str) -> None:
            try:
                try:
                    if on_error is not None:
                        on_error(msg)
                except Exception:
                    pass  # on_error itself must not escape
            finally:
                _cleanup()

        signals.finished.connect(_on_fin)
        signals.error.connect(_on_err)
        self._pool.start(task)
