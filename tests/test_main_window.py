from pathlib import Path

from app.db.database import Database
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.main_window import MainWindow


def test_main_window_shows_title_and_import_button(qtbot, tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    def connection_factory():
        return Database.open(db_path)
    cache = ThumbnailCache(tmp_path / "thumbnails")
    window = MainWindow(connection_factory=connection_factory, thumbnail_cache=cache)
    qtbot.addWidget(window)

    assert window.windowTitle() == "光伏施工照片台账"
    assert window.import_button.text() == "导入照片"
