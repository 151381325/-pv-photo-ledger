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

    def run(
        self,
        fn: Callable[[], Any],
        on_finished: Callable[[object], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        signals = _TaskSignals()
        task = _Runnable(fn, signals)

        def _cleanup() -> None:
            with contextlib.suppress(RuntimeError):
                signals.finished.disconnect()
            with contextlib.suppress(RuntimeError):
                signals.error.disconnect()

        def _on_fin(result: object) -> None:
            try:
                if on_finished is not None:
                    on_finished(result)
            except Exception:
                pass  # user callback must not break cleanup
            finally:
                _cleanup()

        def _on_err(msg: str) -> None:
            try:
                if on_error is not None:
                    on_error(msg)
            except Exception:
                pass
            finally:
                _cleanup()

        signals.finished.connect(_on_fin)
        signals.error.connect(_on_err)
        self._pool.start(task)
