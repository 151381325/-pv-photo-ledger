from pathlib import Path

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.domain.models import PhotoPatch, PhotoRecord
from app.services.archive_service import ArchiveService
from app.services.excel_export import build_workbook, save_workbook_exclusive
from app.services.import_service import ImportService
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.ledger_controller import ConnectionFactory, LedgerController
from app.ui.ledger_filters import LedgerFilters, filter_photos
from app.ui.widgets.archive_dialog import ArchiveDialog
from app.ui.widgets.batch_editor import BatchEditor
from app.ui.widgets.export_button import ExportButton
from app.ui.widgets.import_button import ImportButton
from app.ui.widgets.ledger_filters import LedgerFilterWidget
from app.ui.widgets.ledger_table import LedgerTable
from app.ui.widgets.photo_editor import PhotoEditor
from app.ui.widgets.photo_grid import PhotoGrid
from app.ui.workers import WorkerRunner


class MainWindow(QMainWindow):
    def __init__(
        self,
        connection_factory: ConnectionFactory,
        thumbnail_cache: ThumbnailCache,
    ) -> None:
        super().__init__()
        self.setWindowTitle("光伏施工照片台账")
        self.resize(1280, 800)

        self._db_factory = connection_factory
        self._cache = thumbnail_cache
        self._controller = LedgerController(connection_factory, thumbnail_cache)
        self._runner = WorkerRunner(self)
        self._all_photos: tuple[PhotoRecord, ...] = ()
        self._filters = LedgerFilters()
        self._selected_ids: set[str] = set()
        self._syncing_selection = False

        # --- toolbar ---
        self.import_button = ImportButton()
        self.import_button.clicked.connect(self._on_import_clicked)

        self._grid_btn = QPushButton("网格视图")
        self._table_btn = QPushButton("列表视图")
        self._delete_btn = QPushButton("删除选中")
        self._archive_btn = QPushButton("归档照片")
        self._export_btn = ExportButton()

        self._status_label = QLabel("")
        self._toolbar_buttons = [
            self.import_button, self._grid_btn, self._table_btn,
            self._delete_btn, self._archive_btn, self._export_btn,
        ]

        toolbar = QHBoxLayout()
        toolbar.addWidget(self.import_button)
        toolbar.addWidget(self._grid_btn)
        toolbar.addWidget(self._table_btn)
        toolbar.addWidget(self._delete_btn)
        toolbar.addWidget(self._archive_btn)
        toolbar.addWidget(self._export_btn)
        toolbar.addWidget(self._status_label)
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

        self._grid.selection_changed.connect(self._on_grid_selection)
        self._table.selection_changed.connect(self._on_table_selection)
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
        self._archive_btn.clicked.connect(self._on_archive)
        self._export_btn.export_requested.connect(self._on_export)

        # --- initial refresh ---
        self._refresh()

    # ------------------------------------------------------------------
    # busy state
    # ------------------------------------------------------------------

    def _set_busy(self, busy: bool) -> None:
        self._status_label.setText("处理中…" if busy else "")
        for btn in self._toolbar_buttons:
            btn.setEnabled(not busy)
        if busy:
            self._editor.set_busy(True)
            self._batch_editor.confirm_button.setEnabled(False)
        else:
            self._editor.set_busy(False)
            self._batch_editor.confirm_button.setEnabled(
                len(self._batch_editor.photo_ids) > 0
            )
            self._restore_export_button()

    def _restore_export_button(self) -> None:
        filtered = filter_photos(self._all_photos, self._filters)
        self._export_btn.set_record_count(len(filtered))

    # ------------------------------------------------------------------
    # internal
    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        self._all_photos = self._controller.all_photos()
        self._apply_filters()

    def _apply_filters(self) -> None:
        filtered = filter_photos(self._all_photos, self._filters)
        visible_ids = {p.id for p in filtered}
        self._selected_ids &= visible_ids

        self._syncing_selection = True
        try:
            self._grid.set_photos(filtered)
            self._table.set_photos(filtered)
            self._grid.set_selected_ids(self._selected_ids)
            self._table.set_selected_ids(self._selected_ids)
        finally:
            self._syncing_selection = False

        self._sync_batch_editor()
        self._export_btn.set_record_count(len(filtered))

    def _sync_batch_editor(self) -> None:
        if self._selected_ids:
            matching = [p for p in self._all_photos if p.id in self._selected_ids]
            self._batch_editor.set_photos(tuple(matching))
        else:
            self._batch_editor.set_photos(())

    # ------------------------------------------------------------------
    # selection — bidirectional sync
    # ------------------------------------------------------------------

    def _on_grid_selection(self, ids: tuple[str, ...]) -> None:
        if self._syncing_selection:
            return
        self._selected_ids = set(ids)
        self._syncing_selection = True
        try:
            self._table.set_selected_ids(self._selected_ids)
        finally:
            self._syncing_selection = False
        self._sync_batch_editor()

    def _on_table_selection(self, ids: tuple[str, ...]) -> None:
        if self._syncing_selection:
            return
        self._selected_ids = set(ids)
        self._syncing_selection = True
        try:
            self._grid.set_selected_ids(self._selected_ids)
        finally:
            self._syncing_selection = False
        self._sync_batch_editor()

    # ------------------------------------------------------------------
    # import
    # ------------------------------------------------------------------

    def _on_import_clicked(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        paths_str, _ = QFileDialog.getOpenFileNames(
            self, "选择施工照片", "",
            "施工照片 (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)",
        )
        if not paths_str:
            return

        paths = tuple(Path(p) for p in paths_str)
        self._set_busy(True)

        def _import_task() -> object:
            db = self._db_factory()
            try:
                svc = ImportService(db, self._cache)
                return svc.import_paths(paths)
            finally:
                db.close()

        def _on_done(result: object) -> None:
            try:
                from app.domain.models import ImportResult
                r: ImportResult = result  # type: ignore[assignment]
                self.import_button.setText(
                    f"成功 {len(r.imported)}  "
                    f"跳过 {len(r.skipped)}  "
                    f"失败 {len(r.failures)}"
                )
                self.import_button.imported.emit(r.imported)
                self._refresh()
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "导入失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_import_task, on_finished=_on_done, on_error=_on_error)

    # ------------------------------------------------------------------
    # filters
    # ------------------------------------------------------------------

    def _on_filters_changed(self, filters: LedgerFilters) -> None:
        self._filters = filters
        self._apply_filters()

    # ------------------------------------------------------------------
    # editor
    # ------------------------------------------------------------------

    def _on_double_clicked(self, photo_id: str) -> None:
        for p in self._all_photos:
            if p.id == photo_id:
                self._editor.load_photo(p)
                return

    def _on_photo_saved(self, photo_id: str, patch: PhotoPatch) -> None:
        self._set_busy(True)

        def _task() -> None:
            self._controller.update_photo(photo_id, patch)

        def _on_done(_: object) -> None:
            try:
                self._refresh()
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "保存失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_task, on_finished=_on_done, on_error=_on_error)

    # ------------------------------------------------------------------
    # batch edit
    # ------------------------------------------------------------------

    def _on_batch_apply(self) -> None:
        patch = self._batch_editor.build_patch()
        ids = self._batch_editor.photo_ids
        if not ids:
            return
        self._set_busy(True)

        def _task() -> None:
            self._controller.batch_update(ids, patch)

        def _on_done(_: object) -> None:
            try:
                self._refresh()
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "批量修改失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_task, on_finished=_on_done, on_error=_on_error)

    # ------------------------------------------------------------------
    # delete
    # ------------------------------------------------------------------

    def _on_delete(self) -> None:
        ids = tuple(self._selected_ids)
        if not ids:
            return

        confirmed = self._controller.confirm_delete(ids)
        if confirmed is None:
            return

        self._set_busy(True)

        def _task() -> object:
            return self._controller.delete_confirmed(confirmed)

        def _on_done(r: object) -> None:
            try:
                results = r  # type: ignore[assignment]
                cache_errors = [item for item in results if item[1] is not None]
                if cache_errors:
                    detail = "\n".join(f"{pid}: {err}" for pid, err in cache_errors)
                    QMessageBox.warning(
                        self, "部分清理失败",
                        f"台账记录已删除，但部分缩略图清理失败:\n{detail}",
                    )
                self._refresh()
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "删除失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_task, on_finished=_on_done, on_error=_on_error)

    # ------------------------------------------------------------------
    # archive
    # ------------------------------------------------------------------

    def _on_archive(self) -> None:
        ids = tuple(self._selected_ids)
        if not ids:
            return

        photos = [p for p in self._all_photos if p.id in ids]
        if not photos:
            return

        dlg = ArchiveDialog(tuple(photos), self)
        if not dlg.exec():
            return

        root = dlg.archive_root()
        if root is None:
            return

        self._set_busy(True)

        def _task() -> object:
            svc = ArchiveService(self._db_factory)
            return svc.archive(tuple(photos), root)

        def _on_done(r: object) -> None:
            try:
                from app.domain.models import ArchiveBatchResult
                result: ArchiveBatchResult = r  # type: ignore[assignment]
                msgs: list[str] = []
                if result.succeeded:
                    msgs.append(f"成功: {len(result.succeeded)} 张")
                if result.failed:
                    msgs.append(f"失败: {len(result.failed)} 张")
                if result.unexecuted:
                    msgs.append(f"未执行: {len(result.unexecuted)} 张")
                if result.failed:
                    lines = []
                    for item in result.failed:
                        parts = [f"{item.photo_id}: {item.reason}"]
                        if item.destination != Path():
                            parts.append(f"  目标: {item.destination}")
                            parts.append("  文件已保留但未登记，需要人工处理或重试")
                        lines.append("\n".join(parts))
                    msgs.append("\n失败详情:\n" + "\n\n".join(lines))
                if result.warnings:
                    msgs.append("\n警告:\n" + "\n".join(result.warnings))
                if msgs:
                    QMessageBox.information(
                        self, "归档完成", "\n".join(msgs),
                    )
                self._refresh()
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "归档失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_task, on_finished=_on_done, on_error=_on_error)

    # ------------------------------------------------------------------
    # export
    # ------------------------------------------------------------------

    def _on_export(self, path: Path) -> None:
        filtered = filter_photos(self._all_photos, self._filters)
        if not filtered:
            return

        destination = path.resolve()
        self._set_busy(True)

        def _task() -> None:
            wb = build_workbook(filtered)
            save_workbook_exclusive(wb, destination)

        def _on_done(_: object) -> None:
            try:
                QMessageBox.information(
                    self, "导出完成",
                    f"施工照片台账已导出到:\n{destination}",
                )
            finally:
                self._set_busy(False)

        def _on_error(msg: str) -> None:
            try:
                QMessageBox.warning(self, "导出失败", msg)
            finally:
                self._set_busy(False)

        self._runner.run(_task, on_finished=_on_done, on_error=_on_error)
