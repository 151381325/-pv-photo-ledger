from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from app.ui.widgets.import_button import ImportButton


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("光伏施工照片台账")
        self.resize(1280, 800)

        self.import_button = ImportButton()
        empty_label = QLabel("选择施工照片开始整理。")

        layout = QVBoxLayout()
        layout.addWidget(self.import_button)
        layout.addWidget(empty_label)
        layout.addStretch()

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)
