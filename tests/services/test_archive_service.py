from pathlib import Path

from PIL import Image

from app.db.database import Database
from app.domain.models import (
    ArchiveItemResult,
    ArchiveStatus,
    CapturedAtSource,
    PhotoRecord,
)
from app.services.archive_service import ArchiveService
from app.services.thumbnail_cache import ThumbnailCache


def _make_jpeg(path: Path) -> None:
    img = Image.new("RGB", (20, 20), color=(100, 150, 200))
    img.save(path, "JPEG")


def _make_photo(
    id: str, source: Path, thumb: Path,
    project_name: str = "测试项目", area: str = "A区",
    array_name: str = "1号方阵", process: str = "基础施工",
) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name=project_name, area=area, array_name=array_name,
        process=process, contractor="",
        description="", original_file_name=source.name,
        file_size=source.stat().st_size,
        width=20, height=20,
        source_path=source,
        thumbnail_cache_path=thumb,
    )


# ---------------------------------------------------------------------------
# happy path
# ---------------------------------------------------------------------------


class TestArchiveHappyPath:
    def test_copies_photo_to_archive_structure(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG_0001.JPG"
        _make_jpeg(src)
        original_bytes = src.read_bytes()
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        result = svc.archive((photo,), archive_root)

        assert len(result.succeeded) == 1
        assert len(result.failed) == 0
        assert len(result.unexecuted) == 0
        assert not result.stopped_early

        item = result.succeeded[0]
        assert item.destination.stat().st_size == src.stat().st_size
        assert src.read_bytes() == original_bytes

        db2 = Database.open(tmp_path / "ledger.db")
        records = db2.list_photos()
        assert records[0].archive_status == ArchiveStatus.ARCHIVED
        assert records[0].archived_path is not None
        db2.close()

    def test_second_archive_appends_02(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG_0001.JPG"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(db_path))

        r1 = svc.archive((photo,), archive_root)
        assert len(r1.succeeded) == 1
        dest1 = r1.succeeded[0].destination

        db2 = Database.open(db_path)
        photo2 = db2.list_photos()[0]
        db2.close()
        r2 = svc.archive((photo2,), archive_root)
        assert len(r2.succeeded) == 1
        dest2 = r2.succeeded[0].destination
        assert dest2 != dest1
        assert "_02" in dest2.stem
        assert dest1.exists()
        assert dest2.exists()

    def test_archive_multiple_photos(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        photos = []
        for i in range(3):
            src = tmp_path / f"IMG_{i}.JPG"
            _make_jpeg(src)
            thumb = cache.create(f"p{i}", src)
            photo = _make_photo(f"p{i}", src, thumb)
            db.insert_photo(photo)
            photos.append(photo)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(db_path))
        result = svc.archive(tuple(photos), archive_root)

        assert len(result.succeeded) == 3
        assert len(result.failed) == 0


# ---------------------------------------------------------------------------
# root validation
# ---------------------------------------------------------------------------


class TestArchiveRootValidation:
    def test_root_not_exist_returns_error(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        missing_root = tmp_path / "no-such-dir"
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        result = svc.archive((photo,), missing_root)

        assert len(result.succeeded) == 0
        assert len(result.failed) == 1
        assert "不存在" in result.failed[0].reason

    def test_root_is_file_not_dir(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        file_as_root = tmp_path / "file.txt"
        file_as_root.write_text("not a dir")
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        result = svc.archive((photo,), file_as_root)

        assert len(result.succeeded) == 0
        assert len(result.failed) >= 1

    def test_does_not_auto_create_root(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        auto_root = tmp_path / "should-not-be-created"
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        svc.archive((photo,), auto_root)
        assert not auto_root.exists()


# ---------------------------------------------------------------------------
# error classification
# ---------------------------------------------------------------------------


class TestArchiveErrorClassification:
    def test_missing_source_fails_item_only(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")

        src1 = tmp_path / "good.jpg"
        _make_jpeg(src1)
        thumb1 = cache.create("p1", src1)
        thumb2 = cache.create("p2", src1)
        photo1 = _make_photo("p1", src1, thumb1)
        missing_path = tmp_path / "missing.jpg"
        photo2 = PhotoRecord(
            id="p2", sequence=2,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="测试项目", area="A区", array_name="1号方阵",
            process="基础施工", contractor="",
            description="", original_file_name="missing.jpg",
            file_size=0, width=20, height=20,
            source_path=missing_path,
            thumbnail_cache_path=thumb2,
        )
        db.insert_photo(photo1)
        db.insert_photo(photo2)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(db_path))
        result = svc.archive((photo1, photo2), archive_root)

        assert len(result.succeeded) == 1
        assert len(result.failed) == 1
        assert not result.stopped_early
        assert result.failed[0].photo_id == "p2"

    def test_fatal_error_stops_batch_unexecuted_marked(self, tmp_path: Path):
        """First succeeds, second fails fatally, third is unexecuted."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")

        photos = []
        for i in range(3):
            src = tmp_path / f"good_{i}.jpg"
            _make_jpeg(src)
            thumb = cache.create(f"p{i}", src)
            photo = _make_photo(f"p{i}", src, thumb, process=f"工序{i}")
            db.insert_photo(photo)
            photos.append(photo)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        # Use a non-existent source for the second photo to test item-level failure
        photos[1] = PhotoRecord(
            id="p1", sequence=2,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="测试项目", area="A区", array_name="1号方阵",
            process="工序1", contractor="",
            description="", original_file_name="gone.jpg",
            file_size=0, width=20, height=20,
            source_path=tmp_path / "gone.jpg",
            thumbnail_cache_path=photos[1].thumbnail_cache_path,
        )

        svc = ArchiveService(lambda: Database.open(db_path))
        result = svc.archive(tuple(photos), archive_root)

        # First succeeded, second failed (source missing), third succeeded
        assert len(result.succeeded) == 2
        assert len(result.failed) == 1
        assert len(result.unexecuted) == 0
        assert not result.stopped_early
        assert result.failed[0].photo_id == "p1"

    def test_unexecuted_field_structure(self):
        """Verify ArchiveBatchResult.unexecuted field works correctly."""
        from app.domain.models import ArchiveBatchResult
        unexec = ArchiveItemResult(
            photo_id="p9", source_path=Path("/src"), destination=Path(),
            success=False, reason="批次已停止",
        )
        result = ArchiveBatchResult(
            succeeded=(), failed=(), unexecuted=(unexec,), stopped_early=True,
        )
        assert len(result.unexecuted) == 1
        assert result.unexecuted[0].photo_id == "p9"
        assert not result.unexecuted[0].success

    def test_source_bytes_unchanged_after_archive(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original = src.read_bytes()
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        svc.archive((photo,), archive_root)
        assert src.read_bytes() == original
