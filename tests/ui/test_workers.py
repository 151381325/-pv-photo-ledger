import threading
from pathlib import Path

from PySide6.QtCore import QThread

from app.db.database import Database
from app.ui.workers import WorkerRunner


class TestWorkerRunnerLifecycle:
    def test_active_count_during_and_after_task(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        started = threading.Event()
        done_flag = threading.Event()

        def long_task() -> int:
            started.set()
            done_flag.wait(timeout=5)
            return 1

        runner.run(long_task)
        assert started.wait(timeout=3)
        assert runner.active_task_count == 1
        done_flag.set()
        qtbot.waitUntil(lambda: runner.active_task_count == 0, timeout=3000)

    def test_active_count_released_on_error(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        runner.run(lambda: (_ for _ in ()).throw(ValueError("fail")))
        qtbot.waitUntil(lambda: runner.active_task_count == 0, timeout=3000)

    def test_active_count_released_on_callback_exception(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        errors: list[str] = []

        def bad_cb(v):
            raise RuntimeError("cb boom")

        runner.run(lambda: "ok", on_finished=bad_cb, on_error=lambda m: errors.append(m))
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)
        assert runner.active_task_count == 0
        assert len(errors) == 1
        assert "界面更新失败" in errors[0]

    def test_on_finished_and_on_error_both_raise_cleanup_still_runs(self, tmp_path, qtbot):
        """If on_finished raises and the fallback on_error also raises,
        cleanup must still execute and active_task_count must be 0."""
        runner = WorkerRunner()

        def bad_fin(v):
            raise RuntimeError("fin boom")

        def bad_err(msg):
            raise RuntimeError("err boom")

        runner.run(lambda: "ok", on_finished=bad_fin, on_error=bad_err)
        qtbot.waitUntil(lambda: runner.active_task_count == 0, timeout=3000)


class TestWorkerRunnerThreadSafety:
    def test_real_sqlite_in_background_thread(self, tmp_path: Path, qtbot):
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

        runner.run(db_task, on_finished=lambda v: results.append(v))
        qtbot.waitUntil(lambda: len(results) > 0, timeout=3000)
        assert results[0] == 1

    def test_error_message_no_traceback(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        errors: list[str] = []
        runner.run(
            lambda: (_ for _ in ()).throw(ValueError("测试错误")),
            on_error=lambda m: errors.append(m),
        )
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)
        assert "Traceback" not in errors[0]

    def test_callbacks_run_in_main_thread(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        main_thread = QThread.currentThread()
        fin: list[QThread] = []
        err: list[QThread] = []

        runner.run(lambda: 1, on_finished=lambda v: fin.append(QThread.currentThread()))
        runner.run(
            lambda: (_ for _ in ()).throw(RuntimeError("x")),
            on_error=lambda m: err.append(QThread.currentThread()),
        )
        qtbot.waitUntil(lambda: len(fin) > 0 and len(err) > 0, timeout=3000)
        assert fin[0] is main_thread
        assert err[0] is main_thread

    def test_consecutive_tasks_no_leak(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        calls: list[str] = []
        runner.run(lambda: "a", on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 1, timeout=3000)
        runner.run(lambda: "b", on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 2, timeout=3000)
        assert calls == ["fin_a", "fin_b"]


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
