from pathlib import Path

from PySide6.QtCore import QThread

from app.db.database import Database
from app.ui.workers import WorkerRunner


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

        def on_done(count):
            results.append(count)

        runner.run(db_task, on_finished=on_done)
        qtbot.waitUntil(lambda: len(results) > 0, timeout=3000)
        assert results[0] == 1

    def test_error_message_is_chinese_and_user_friendly(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        errors: list[str] = []

        runner.run(
            lambda: (_ for _ in ()).throw(ValueError("测试错误详情")),
            on_error=lambda msg: errors.append(msg),
        )
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)
        assert len(errors) == 1
        assert "Traceback" not in errors[0]

    def test_callbacks_run_in_main_thread(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        main_thread = QThread.currentThread()
        fin_threads: list[QThread] = []
        err_threads: list[QThread] = []

        def ok_task() -> int:
            return 1

        def fail_task() -> None:
            raise RuntimeError("x")

        runner.run(ok_task, on_finished=lambda v: fin_threads.append(QThread.currentThread()))
        runner.run(fail_task, on_error=lambda m: err_threads.append(QThread.currentThread()))

        qtbot.waitUntil(lambda: len(fin_threads) > 0, timeout=3000)
        qtbot.waitUntil(lambda: len(err_threads) > 0, timeout=3000)
        assert fin_threads[0] is main_thread
        assert err_threads[0] is main_thread

    def test_consecutive_tasks_dont_invoke_old_callbacks(self, tmp_path: Path, qtbot):
        runner = WorkerRunner()
        calls: list[str] = []

        runner.run(lambda: "a", on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 1, timeout=3000)

        runner.run(lambda: "b", on_finished=lambda v: calls.append(f"fin_{v}"))
        qtbot.waitUntil(lambda: len(calls) >= 2, timeout=3000)
        assert calls == ["fin_a", "fin_b"]

    def test_callback_exception_does_not_leak_to_next_task(self, tmp_path: Path, qtbot):
        """When a user callback raises, _cleanup must still run;
        the next task must only call its own callback."""
        runner = WorkerRunner()
        fin1: list[str] = []
        fin2: list[str] = []

        def bad_callback(v):
            fin1.append("cb1")
            raise RuntimeError("user callback explosion")

        runner.run(lambda: "t1", on_finished=bad_callback)
        qtbot.waitUntil(lambda: len(fin1) >= 1, timeout=3000)

        runner.run(lambda: "t2", on_finished=lambda v: fin2.append("cb2"))
        qtbot.waitUntil(lambda: len(fin2) >= 1, timeout=3000)

        assert fin1 == ["cb1"]
        assert fin2 == ["cb2"]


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
