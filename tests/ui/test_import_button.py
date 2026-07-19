from pathlib import Path

from app.domain.models import (
    CapturedAtSource,
    ImportFailure,
    ImportResult,
    PhotoRecord,
)
from app.ui.widgets.import_button import ImportButton


def _make_record(id: str, source: str = "/p/img.JPG") -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="",
        area="",
        array_name="",
        process="",
        contractor="",
        description="",
        original_file_name=f"IMG_{id}.JPG",
        file_size=1000,
        width=800,
        height=600,
        source_path=Path(source),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
    )


def _fake_import_result(
    imported: tuple[PhotoRecord, ...] = (),
    skipped: tuple[Path, ...] = (),
    failures: tuple[ImportFailure, ...] = (),
) -> ImportResult:
    return ImportResult(imported=imported, skipped=skipped, failures=failures)


class TestImportButtonContract:
    def test_no_service_call_when_no_file_selected(self, qtbot, monkeypatch):
        """Selecting no files must not call the import service."""
        called = []

        def fake_service(paths):
            called.append(paths)
            return _fake_import_result()

        btn = ImportButton(import_service=fake_service)
        qtbot.addWidget(btn)

        # Simulate empty selection
        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: ([], ""),
        )
        btn.click()
        assert called == []

    def test_selected_paths_passed_to_service(self, qtbot, monkeypatch):
        """Selected file paths must be passed to the import service."""
        received = []

        def fake_service(paths):
            received.append(paths)
            return _fake_import_result()

        btn = ImportButton(import_service=fake_service)
        qtbot.addWidget(btn)

        fake_paths = ["C:/photos/a.jpg", "C:/photos/b.png"]
        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: (fake_paths, ""),
        )
        btn.click()

        assert len(received) == 1
        assert received[0] == tuple(Path(p) for p in fake_paths)

    def test_imported_signal_emits_imported_records(self, qtbot, monkeypatch):
        """The imported signal must carry tuple[PhotoRecord, ...] from result."""
        r1 = _make_record("a")
        r2 = _make_record("b")
        result = _fake_import_result(imported=(r1, r2))
        emitted = []

        btn = ImportButton(import_service=lambda paths: result)
        qtbot.addWidget(btn)
        btn.imported.connect(lambda records: emitted.append(records))

        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: (["x.jpg"], ""),
        )
        btn.click()

        assert len(emitted) == 1
        assert emitted[0] == (r1, r2)

    def test_displays_success_skip_failure_counts(self, qtbot, monkeypatch):
        """After import, the button text must show success/skip/failure counts."""
        result = _fake_import_result(
            imported=(_make_record("a"), _make_record("b")),
            skipped=(Path("/skip.jpg"),),
            failures=(ImportFailure(Path("/bad.jpg"), "error"),),
        )

        btn = ImportButton(import_service=lambda paths: result)
        qtbot.addWidget(btn)

        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: (["x.jpg"], ""),
        )
        btn.click()

        text = btn.text()
        assert "成功 2" in text
        assert "跳过 1" in text
        assert "失败 1" in text

    def test_button_text_unchanged_for_empty_result(self, qtbot, monkeypatch):
        """Button text stays '导入照片' when result has zero total items."""
        result = _fake_import_result()

        btn = ImportButton(import_service=lambda paths: result)
        qtbot.addWidget(btn)
        original = btn.text()

        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: (["x.jpg"], ""),
        )
        btn.click()

        assert btn.text() == original

    def test_emits_empty_tuple_when_all_skipped_or_failed(self, qtbot, monkeypatch):
        """imported signal must emit an empty tuple when nothing was imported."""
        result = _fake_import_result(
            skipped=(Path("/skip.jpg"),),
            failures=(ImportFailure(Path("/bad.jpg"), "err"),),
        )
        emitted = []

        btn = ImportButton(import_service=lambda paths: result)
        qtbot.addWidget(btn)
        btn.imported.connect(lambda records: emitted.append(records))

        monkeypatch.setattr(
            "app.ui.widgets.import_button.QFileDialog.getOpenFileNames",
            lambda *a, **kw: (["x.jpg"], ""),
        )
        btn.click()

        assert len(emitted) == 1
        assert emitted[0] == ()
