from pathlib import Path

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.widgets.batch_editor import BatchEditor


def _make_photo(id: str) -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="旧项目",
        area="旧区域",
        array_name="",
        process="旧工序",
        contractor="",
        description="原始说明",
        original_file_name=f"IMG_{id}.JPG",
        file_size=1000,
        width=800,
        height=600,
        source_path=Path(f"/photos/{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
        notes="原始备注",
    )


class TestBatchPatchConstruction:
    def test_only_checked_fields_in_patch(self, qtbot):
        """Only fields the user has checked+filled are included in PhotoPatch."""
        editor = BatchEditor()
        qtbot.addWidget(editor)

        # User checks project_name and fills it
        editor.project_check.setChecked(True)
        editor.project_edit.setText("新项目")
        # User checks process and fills it
        editor.process_check.setChecked(True)
        editor.process_edit.setText("新工序")
        # User does NOT check area, description, notes

        patch = editor.build_patch()
        assert patch.project_name == "新项目"
        assert patch.process == "新工序"
        # Unchecked fields must be None (not overwritten)
        assert patch.area is None
        assert patch.description is None
        assert patch.notes is None

    def test_unchecked_field_not_in_patch_even_if_filled(self, qtbot):
        """A field that has text but is not checked must stay None."""
        editor = BatchEditor()
        qtbot.addWidget(editor)

        editor.project_check.setChecked(False)
        editor.project_edit.setText("不应该覆盖")

        patch = editor.build_patch()
        assert patch.project_name is None

    def test_checked_field_empty_string_means_clear(self, qtbot):
        """Checked field with empty text sends empty string to clear it."""
        editor = BatchEditor()
        qtbot.addWidget(editor)

        editor.process_check.setChecked(True)
        editor.process_edit.setText("")

        patch = editor.build_patch()
        assert patch.process == ""


class TestBatchEditorUi:
    def test_shows_affected_count(self, qtbot):
        editor = BatchEditor()
        qtbot.addWidget(editor)

        photos = tuple(_make_photo(f"p{i}") for i in range(3))
        editor.set_photos(photos)

        assert "3" in editor.count_label.text()

    def test_zero_photos_disables_confirm(self, qtbot):
        editor = BatchEditor()
        qtbot.addWidget(editor)
        editor.set_photos(())
        assert not editor.confirm_button.isEnabled()
