from pathlib import Path

from PIL import Image

from app.db.database import Database
from app.domain.models import (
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
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        result = svc.archive((photo,), archive_root)

        assert len(result.succeeded) == 1
        assert len(result.failed) == 0
        assert not result.stopped_early

        item = result.succeeded[0]
        assert item.success
        assert item.destination.exists()
        # Verify copy is identical size
        assert item.destination.stat().st_size == src.stat().st_size
        # Source untouched
        assert src.read_bytes() == original_bytes
        # DB updated
        db2 = Database.open(tmp_path / "ledger.db")
        records = db2.list_photos()
        assert len(records) == 1
        assert records[0].archive_status == ArchiveStatus.ARCHIVED
        assert records[0].archived_path is not None
        assert records[0].new_file_name != ""
        db2.close()

    def test_second_archive_to_same_root_appends_02(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG_0001.JPG"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        archive_root = tmp_path / "archive"
        svc = ArchiveService(lambda: Database.open(db_path))

        r1 = svc.archive((photo,), archive_root)
        assert len(r1.succeeded) == 1
        dest1 = r1.succeeded[0].destination

        # Archive same photo again (re-read from DB)
        db2 = Database.open(db_path)
        photo2 = db2.list_photos()[0]
        db2.close()
        r2 = svc.archive((photo2,), archive_root)
        assert len(r2.succeeded) == 1
        dest2 = r2.succeeded[0].destination
        assert dest2 != dest1
        assert "_02" in dest2.stem or dest2.name != dest1.name
        assert dest1.exists()
        assert dest2.exists()

    def test_archive_multiple_photos(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        photos = []
        for i in range(3):
            src = tmp_path / f"IMG_{i:04d}.JPG"
            _make_jpeg(src)
            thumb = cache.create(f"p{i}", src)
            photo = _make_photo(f"p{i}", src, thumb)
            db.insert_photo(photo)
            photos.append(photo)

        archive_root = tmp_path / "archive"
        svc = ArchiveService(lambda: Database.open(db_path))
        result = svc.archive(tuple(photos), archive_root)

        assert len(result.succeeded) == 3
        assert len(result.failed) == 0
        for item in result.succeeded:
            assert item.destination.exists()


# ---------------------------------------------------------------------------
# error handling
# ---------------------------------------------------------------------------


class TestArchiveErrors:
    def test_missing_source_fails_item_only(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")

        src1 = tmp_path / "good.jpg"
        _make_jpeg(src1)
        thumb1 = cache.create("p1", src1)
        # Create record for missing file — point to non-existent path
        missing_path = tmp_path / "missing.jpg"
        thumb2 = cache.create("p2", src1)  # use src1 for thumb creation
        photo1 = _make_photo("p1", src1, thumb1)
        # Manually construct photo2 with file_size=0 since the file is missing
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
        svc = ArchiveService(lambda: Database.open(db_path))
        result = svc.archive((photo1, photo2), archive_root)

        assert len(result.succeeded) == 1
        assert len(result.failed) == 1
        assert not result.stopped_early
        assert result.failed[0].photo_id == "p2"

    def test_source_bytes_unchanged_after_archive(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original_bytes = src.read_bytes()
        thumb = cache.create("p1", src)
        photo = _make_photo("p1", src, thumb)
        db.insert_photo(photo)

        archive_root = tmp_path / "archive"
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        svc.archive((photo,), archive_root)

        assert src.read_bytes() == original_bytes
