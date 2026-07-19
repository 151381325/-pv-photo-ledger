import sys

from PySide6.QtWidgets import QApplication

from app.db.database import Database
from app.platform_paths import app_data_path, cache_path
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.main_window import MainWindow


def main() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("光伏施工照片台账")
    application.setOrganizationName("光伏施工照片台账")

    db_path = app_data_path() / "pv-photo-ledger.db"
    thumbnail_cache = ThumbnailCache(cache_path())

    def connection_factory() -> Database:
        return Database.open(db_path)

    window = MainWindow(
        connection_factory=connection_factory,
        thumbnail_cache=thumbnail_cache,
    )
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
