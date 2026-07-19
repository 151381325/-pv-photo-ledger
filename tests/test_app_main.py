import pytest
from PySide6.QtWidgets import QApplication


class SpyDatabase:
    """Records close() calls for direct verification."""

    def __init__(self) -> None:
        self.close_calls = 0

    def list_photos(self) -> list:
        return []

    def close(self) -> None:
        self.close_calls += 1


def _spy_factory(spy: SpyDatabase):
    """Return a FakeDatabase class whose open() always returns the same spy."""

    class _FakeDB:
        @staticmethod
        def open(path: object) -> SpyDatabase:
            return spy

    return _FakeDB


class TestMainAppSetup:
    def test_sets_application_name(self, tmp_path, monkeypatch, qtbot):
        """main() must set QApplication.applicationName before path resolution."""
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.cache_path", lambda: tmp_path)

        from app.main import main

        main()

        assert app.applicationName() == "光伏施工照片台账"

    def test_creates_database_at_app_data_path(self, tmp_path, monkeypatch, qtbot):
        """main() opens a real Database at app_data_path() / pv-photo-ledger.db."""
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.cache_path", lambda: tmp_path)

        from app.main import main

        main()

        db_file = tmp_path / "pv-photo-ledger.db"
        assert db_file.exists()


class TestDatabaseCloseGuarantee:
    def test_close_called_once_on_normal_exit(self, tmp_path, monkeypatch, qtbot):
        """db.close() must be called exactly once when exec() returns normally."""
        spy = SpyDatabase()
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.cache_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.Database", _spy_factory(spy))

        from app.main import main

        main()

        assert spy.close_calls == 1

    def test_close_called_once_on_exec_exception(self, tmp_path, monkeypatch, qtbot):
        """db.close() must be called exactly once when exec() raises."""
        spy = SpyDatabase()
        app = QApplication.instance()

        def _raise() -> int:
            raise RuntimeError("boom")

        monkeypatch.setattr(app, "exec", _raise)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.cache_path", lambda: tmp_path)
        monkeypatch.setattr("app.main.Database", _spy_factory(spy))

        from app.main import main

        with pytest.raises(RuntimeError, match="boom"):
            main()

        assert spy.close_calls == 1
