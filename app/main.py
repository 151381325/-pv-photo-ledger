import sys

from PySide6.QtWidgets import QApplication

from app.db.database import Database
from app.platform_paths import app_data_path
from app.ui.main_window import MainWindow


def main() -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("光伏施工照片台账")
    application.setOrganizationName("光伏施工照片台账")

    db = Database.open(app_data_path() / "pv-photo-ledger.db")
    try:
        window = MainWindow()
        window.show()
        return application.exec()
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
