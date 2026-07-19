from pathlib import Path

from app.db.database import Database
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.main_window import MainWindow


def test_main_window_shows_title_and_import_button(qtbot, tmp_path: Path):
    db = Database.open(tmp_path / "ledger.db")
    cache = ThumbnailCache(tmp_path / "thumbnails")
    window = MainWindow(database=db, thumbnail_cache=cache)
    qtbot.addWidget(window)

    assert window.windowTitle() == "光伏施工照片台账"
    assert window.import_button.text() == "导入照片"

    db.close()
