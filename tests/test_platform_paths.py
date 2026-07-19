from PySide6.QtWidgets import QApplication

from app.platform_paths import app_data_path, cache_path


class TestAppDataPath:
    def test_contains_product_name(self, qtbot):
        app = QApplication.instance()
        assert app is not None
        app.setApplicationName("光伏施工照片台账")
        app.setOrganizationName("光伏施工照片台账")
        path = app_data_path()
        assert "光伏施工照片台账" in str(path)

    def test_not_under_generic_python(self, qtbot):
        app = QApplication.instance()
        app.setApplicationName("光伏施工照片台账")
        app.setOrganizationName("光伏施工照片台账")
        path = app_data_path()
        parts = path.parts
        # The leaf directory should be the product name, not "python"
        assert parts[-1] == "光伏施工照片台账"
        assert "python" not in path.parts

    def test_returns_absolute_path(self, qtbot):
        app = QApplication.instance()
        app.setApplicationName("光伏施工照片台账")
        path = app_data_path()
        assert path.is_absolute()


class TestCachePath:
    def test_contains_product_name(self, qtbot):
        app = QApplication.instance()
        app.setApplicationName("光伏施工照片台账")
        app.setOrganizationName("光伏施工照片台账")
        path = cache_path()
        assert "光伏施工照片台账" in str(path)

    def test_not_under_generic_python(self, qtbot):
        app = QApplication.instance()
        app.setApplicationName("光伏施工照片台账")
        app.setOrganizationName("光伏施工照片台账")
        path = cache_path()
        # The path must contain the product name, not "python"
        assert "光伏施工照片台账" in str(path)
        assert "python" not in path.parts

    def test_returns_absolute_path(self, qtbot):
        app = QApplication.instance()
        app.setApplicationName("光伏施工照片台账")
        path = cache_path()
        assert path.is_absolute()
