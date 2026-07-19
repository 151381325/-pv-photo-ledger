

from app.ui.workers import WorkerRunner


class TestWorkerRunner:
    def test_runs_callable_in_background(self, qtbot):
        """WorkerRunner.run() must execute the callable and return its result."""
        runner = WorkerRunner()

        result_holder: list[int] = []

        def task() -> int:
            return 42

        def on_finished(value):
            result_holder.append(value)

        runner.finished.connect(on_finished)
        runner.run(task)

        # Wait for background thread
        qtbot.waitUntil(lambda: len(result_holder) > 0, timeout=2000)

        assert result_holder[0] == 42

    def test_emits_error_on_exception(self, qtbot):
        """WorkerRunner must emit error signal with a user-facing message."""
        runner = WorkerRunner()

        errors: list[str] = []

        def failing_task() -> int:
            raise ValueError("后台处理失败")

        runner.error.connect(lambda msg: errors.append(msg))
        runner.run(failing_task)

        qtbot.waitUntil(lambda: len(errors) > 0, timeout=2000)

        assert len(errors) == 1
        # Must contain user-facing Chinese message, not raw traceback
        assert "失败" in errors[0] or "错误" in errors[0]

    def test_does_not_raise_in_main_thread(self, qtbot):
        """Exceptions from the background task must NOT propagate to main thread."""
        runner = WorkerRunner()

        def failing_task() -> int:
            raise RuntimeError("boom")

        runner.error.connect(lambda msg: None)  # swallow for test
        # This must not raise
        runner.run(failing_task)
        # If we got here without exception, the test passes
