from PySide6.QtWidgets import QApplication

from app.db.database import Database


class TestMainAppSetup:
    def test_sets_application_name(self, tmp_path, monkeypatch, qtbot):
        """main() must set QApplication.applicationName before using QStandardPaths."""
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)

        from app.main import main

        main()

        assert app.applicationName() == "光伏施工照片台账"

    def test_creates_database_at_app_data_path(self, tmp_path, monkeypatch, qtbot):
        """main() opens Database at app_data_path() / pv-photo-ledger.db."""
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)

        from app.main import main

        main()

        db_file = tmp_path / "pv-photo-ledger.db"
        assert db_file.exists()

    def test_database_can_be_reopened_after_main(self, tmp_path, monkeypatch, qtbot):
        """After main() returns, the database is cleanly closed and can be reopened."""
        app = QApplication.instance()
        monkeypatch.setattr(app, "exec", lambda: 0)
        monkeypatch.setattr("app.main.app_data_path", lambda: tmp_path)

        from app.main import main

        main()

        db_file = tmp_path / "pv-photo-ledger.db"
        # Reopening must work — proves db was properly closed
        db = Database.open(db_file)
        assert db.list_photos() == []
        db.close()
