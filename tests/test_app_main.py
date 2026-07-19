from PySide6.QtWidgets import QApplication


class SpyDatabase:
    """Records close() calls for direct verification."""

    def __init__(self) -> None:
        self.close_calls = 0

    def list_photos(self) -> list:
        return []

    def close(self) -> None:
        self.close_calls += 1

    @staticmethod
    def open(path: object) -> "SpyDatabase":
        return SpyDatabase()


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
