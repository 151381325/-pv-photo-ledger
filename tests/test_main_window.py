from app.ui.main_window import MainWindow


def test_main_window_shows_title_and_import_button(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.windowTitle() == "光伏施工照片台账"
    assert window.import_button.text() == "导入照片"
