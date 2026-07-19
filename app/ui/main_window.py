
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.db.database import Database
from app.domain.models import PhotoPatch, PhotoRecord
from app.services.import_service import ImportService
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.ledger_controller import LedgerController
from app.ui.ledger_filters import LedgerFilters, filter_photos
from app.ui.widgets.batch_editor import BatchEditor
from app.ui.widgets.import_button import ImportButton
from app.ui.widgets.ledger_filters import LedgerFilterWidget
from app.ui.widgets.ledger_table import LedgerTable
from app.ui.widgets.photo_editor import PhotoEditor
from app.ui.widgets.photo_grid import PhotoGrid
from app.ui.workers import WorkerRunner


class MainWindow(QMainWindow):
    def __init__(
        self,
        database: Database,
        thumbnail_cache: ThumbnailCache,
    ) -> None:
        super().__init__()
        self.setWindowTitle("光伏施工照片台账")
        self.resize(1280, 800)

        self._db = database
        self._cache = thumbnail_cache
        self._controller = LedgerController(database, thumbnail_cache)
        self._runner = WorkerRunner(self)
        self._all_photos: tuple[PhotoRecord, ...] = ()
        self._filters = LedgerFilters()

        # --- toolbar ---
        self.import_button = ImportButton()
        self._import_svc = ImportService(database, thumbnail_cache)
        self.import_button.set_import_service(self._import_svc.import_paths)
        self.import_button.imported.connect(self._on_imported)

        self._grid_btn = QPushButton("网格视图")
        self._table_btn = QPushButton("列表视图")
        self._delete_btn = QPushButton("删除选中")

        toolbar = QHBoxLayout()
        toolbar.addWidget(self.import_button)
        toolbar.addWidget(self._grid_btn)
        toolbar.addWidget(self._table_btn)
        toolbar.addWidget(self._delete_btn)
        toolbar.addStretch()

        # --- filters (left) ---
        self._filter_widget = LedgerFilterWidget()
        self._filter_widget.filters_changed.connect(self._on_filters_changed)

        # --- content (center) ---
        self._stack = QStackedWidget()
        self._grid = PhotoGrid()
        self._table = LedgerTable()
        self._stack.addWidget(self._grid)
        self._stack.addWidget(self._table)

        self._grid.selection_changed.connect(self._on_selection_changed)
        self._table.selection_changed.connect(self._on_selection_changed)
        self._table.double_clicked.connect(self._on_double_clicked)

        # --- editor (right) ---
        self._editor = PhotoEditor()
        self._editor.saved.connect(self._on_photo_saved)

        self._batch_editor = BatchEditor()
        self._batch_editor.confirm_button.clicked.connect(self._on_batch_apply)

        right_panel = QVBoxLayout()
        right_panel.addWidget(self._editor)
        right_panel.addWidget(self._batch_editor)
        right_widget = QWidget()
        right_widget.setLayout(right_panel)

        # --- splitter ---
        splitter = QSplitter()
        left_widget = QWidget()
        left_widget.setLayout(QVBoxLayout())
        left_widget.layout().addWidget(self._filter_widget)
        splitter.addWidget(left_widget)

        center_widget = QWidget()
        center_layout = QVBoxLayout()
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.addWidget(self._stack)
        center_widget.setLayout(center_layout)
        splitter.addWidget(center_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)

        # --- main layout ---
        main_layout = QVBoxLayout()
        main_layout.addLayout(toolbar)
        main_layout.addWidget(splitter)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

        # --- connections ---
        self._grid_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        self._table_btn.clicked.connect(lambda: self._stack.setCurrentIndex(1))
        self._delete_btn.clicked.connect(self._on_delete)

        # --- initial refresh ---
        self._refresh()

    # ------------------------------------------------------------------
    # internal
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        self._all_photos = self._controller.all_photos()
        self._apply_filters()

    def _apply_filters(self) -> None:
        filtered = filter_photos(self._all_photos, self._filters)
        self._grid.set_photos(filtered)
        self._table.set_photos(filtered)
        # Also update batch editor
        selected = self._grid.selected_ids() or self._table.selected_ids()
        if selected:
            matching = [p for p in filtered if p.id in selected]
            self._batch_editor.set_photos(tuple(matching))

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def _on_imported(self, records: tuple[PhotoRecord, ...]) -> None:
        self._refresh()

    def _on_filters_changed(self, filters: LedgerFilters) -> None:
        self._filters = filters
        self._apply_filters()

    def _on_selection_changed(self, ids: tuple[str, ...]) -> None:
        if ids:
            selected = [p for p in self._all_photos if p.id in ids]
            self._batch_editor.set_photos(tuple(selected))
        else:
            self._batch_editor.set_photos(())

    def _on_double_clicked(self, photo_id: str) -> None:
        for p in self._all_photos:
            if p.id == photo_id:
                self._editor.load_photo(p)
                return

    def _on_photo_saved(self, photo_id: str, patch: PhotoPatch) -> None:
        self._runner.run(lambda: self._controller.update_photo(photo_id, patch))
        self._runner.finished.connect(lambda _: self._refresh())

    def _on_batch_apply(self) -> None:
        patch = self._batch_editor.build_patch()
        ids = self._batch_editor.photo_ids
        if not ids:
            return
        self._runner.run(lambda: self._controller.batch_update(ids, patch))
        self._runner.finished.connect(lambda _: self._refresh())

    def _on_delete(self) -> None:
        ids = self._grid.selected_ids() or self._table.selected_ids()
        if not ids:
            return
        self._runner.run(lambda: self._controller.delete_photos(ids))
        self._runner.finished.connect(lambda _: self._refresh())
