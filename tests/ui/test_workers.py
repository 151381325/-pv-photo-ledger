from pathlib import Path

from PySide6.QtCore import QThread

from app.db.database import Database
from app.ui.workers import WorkerRunner


class TestWorkerRunnerThreadSafety:
    def test_real_sqlite_in_background_thread(self, tmp_path: Path, qtbot):
        """WorkerRunner must be able to open+use+close a Database in a worker thread."""
        db_path = tmp_path / "test.db"
        runner = WorkerRunner()
        results: list[int] = []

        def db_task() -> int:
            db = Database.open(db_path)
            try:
                db.insert_photo(_make_photo("p1", tmp_path))
                return len(db.list_photos())
            finally:
                db.close()

        def on_done(count):
            results.append(count)

        runner.run(db_task, on_finished=on_done)
        qtbot.waitUntil(lambda: len(results) > 0, timeout=3000)
        assert results[0] == 1

    def test_error_message_is_chinese_and_user_friendly(self, tmp_path: Path, qtbot):
        """WorkerRunner error signal must contain Chinese user-facing message, not raw traceback."""
        runner = WorkerRunner()
        errors: list[str] = []

        def failing_task() -> None:
            raise ValueError("测试错误详情")

        runner.run(failing_task, on_error=lambda msg: errors.append(msg))
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)

        assert len(errors) == 1
        msg = errors[0]
        assert "失败" in msg or "错误" in msg
        # Must NOT be a raw traceback dump (tracebacks contain "Traceback")
        assert "Traceback" not in msg

    def test_callbacks_run_in_main_thread(self, tmp_path: Path, qtbot):
        """on_finished and on_error must fire in the GUI main thread."""
        runner = WorkerRunner()
        main_thread = QThread.currentThread()
        finished_threads: list[QThread] = []
        error_threads: list[QThread] = []

        def ok_task() -> int:
            return 1

        def fail_task() -> None:
            raise RuntimeError("x")

        def on_finished(v):
            finished_threads.append(QThread.currentThread())

        def on_error(msg):
            error_threads.append(QThread.currentThread())

        runner.run(ok_task, on_finished=on_finished)
        runner.run(fail_task, on_error=on_error)

        qtbot.waitUntil(lambda: len(finished_threads) > 0, timeout=3000)
        qtbot.waitUntil(lambda: len(error_threads) > 0, timeout=3000)

        assert finished_threads[0] is main_thread
        assert error_threads[0] is main_thread

    def test_consecutive_tasks_dont_invoke_old_callbacks(self, tmp_path: Path, qtbot):
        """Running two tasks in sequence must not cause the first task's
        callback to fire a second time."""
        runner = WorkerRunner()
        calls: list[str] = []

        def task_a() -> str:
            return "a"

        def task_b() -> str:
            return "b"

        runner.run(task_a, on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 1, timeout=3000)

        runner.run(task_b, on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 2, timeout=3000)

        assert calls == ["fin_a", "fin_b"]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_photo(id: str, tmp_path: Path):
    from app.domain.models import CapturedAtSource, PhotoRecord
    src = tmp_path / f"{id}.jpg"
    src.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="", area="", array_name="", process="", contractor="",
        description="", original_file_name=f"{id}.jpg",
        file_size=100, width=10, height=10,
        source_path=src,
        thumbnail_cache_path=tmp_path / f"{id}_thumb.jpg",
    )
