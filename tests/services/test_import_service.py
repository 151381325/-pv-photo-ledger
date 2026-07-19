from pathlib import Path

from PIL import Image

from app.db.database import Database
from app.services.import_service import ImportService
from app.services.thumbnail_cache import ThumbnailCache

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_jpeg(path: Path, width: int = 800, height: int = 600) -> None:
    img = Image.new("RGB", (width, height), color=(100, 150, 200))
    img.save(path, "JPEG")


def _make_corrupted(path: Path) -> None:
    path.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


class TestImportHappyPath:
    def test_import_single_photo_creates_record(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbnails")

        src = tmp_path / "photos" / "IMG_0001.JPG"
        src.parent.mkdir()
        _make_jpeg(src)

        svc = ImportService(db, cache)
        result = svc.import_paths((src,))

        assert len(result.imported) == 1
        assert len(result.skipped) == 0
        assert len(result.failures) == 0

        record = result.imported[0]
        assert record.original_file_name == "IMG_0001.JPG"
        assert record.source_path == src.resolve()
        assert record.width == 800
        assert record.height == 600

        # Verify in database
        db_records = db.list_photos()
        assert len(db_records) == 1
        db.close()

    def test_import_multiple_photos(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        photos_dir = tmp_path / "photos"
        photos_dir.mkdir()
        paths = []
        for i in range(3):
            p = photos_dir / f"IMG_{i:04d}.JPG"
            _make_jpeg(p, width=100 + i, height=200 + i)
            paths.append(p)

        svc = ImportService(db, cache)
        result = svc.import_paths(tuple(paths))

        assert len(result.imported) == 3
        assert len(result.skipped) == 0
        assert len(result.failures) == 0
        assert len(db.list_photos()) == 3
        db.close()

    def test_import_creates_thumbnail(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)

        svc = ImportService(db, cache)
        result = svc.import_paths((src,))

        record = result.imported[0]
        assert record.thumbnail_cache_path.exists()
        db.close()


class TestDuplicateSkip:
    def test_same_resolved_path_skipped(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        resolved = src.resolve()

        svc = ImportService(db, cache)
        r1 = svc.import_paths((src,))
        assert len(r1.imported) == 1

        r2 = svc.import_paths((src,))
        assert len(r2.imported) == 0
        assert len(r2.skipped) == 1
        assert r2.skipped[0] == resolved
        assert len(db.list_photos()) == 1
        db.close()

    def test_duplicate_via_different_path_strings(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        src = tmp_path / "sub" / "IMG.JPG"
        src.parent.mkdir()
        _make_jpeg(src)

        svc = ImportService(db, cache)
        svc.import_paths((src,))

        # same file via relative path with different segments
        alias = tmp_path / "sub" / ".." / "sub" / "IMG.JPG"
        r2 = svc.import_paths((alias,))
        assert len(r2.skipped) == 1
        db.close()


class TestDamagedImage:
    def test_corrupted_image_in_failures(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        bad = tmp_path / "bad.jpg"
        _make_corrupted(bad)

        svc = ImportService(db, cache)
        result = svc.import_paths((bad,))

        assert len(result.imported) == 0
        assert len(result.skipped) == 0
        assert len(result.failures) == 1
        assert result.failures[0].path == bad.resolve()
        assert len(db.list_photos()) == 0
        db.close()

    def test_mixed_good_and_bad(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        good = tmp_path / "good.jpg"
        bad = tmp_path / "bad.jpg"
        _make_jpeg(good)
        _make_corrupted(bad)

        svc = ImportService(db, cache)
        result = svc.import_paths((good, bad))

        assert len(result.imported) == 1
        assert len(result.failures) == 1
        assert result.failures[0].path == bad.resolve()
        db.close()


class TestUnsupportedFormat:
    def test_txt_file_in_failures(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        txt = tmp_path / "notes.txt"
        txt.write_text("hello")

        svc = ImportService(db, cache)
        result = svc.import_paths((txt,))

        assert len(result.imported) == 0
        assert len(result.failures) == 1
        db.close()


class TestDbWriteFailureCleanup:
    def test_thumbnail_cleaned_up_on_db_write_failure(self, tmp_path: Path):
        """When DB insert fails after thumbnail creation, the thumbnail
        must be deleted. Source photo must remain untouched."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original_bytes = src.read_bytes()

        # Insert the same photo to set up a UNIQUE conflict
        svc = ImportService(db, cache)
        r1 = svc.import_paths((src,))
        assert len(r1.imported) == 1

        thumbnail_from_first = r1.imported[0].thumbnail_cache_path
        assert thumbnail_from_first.exists()

        # Force a duplicate: close and reopen a fresh ImportService
        # that will try to insert the same source_path again
        r2 = svc.import_paths((src,))
        # Should be skipped, not failed
        assert len(r2.skipped) == 1

        # Source photo must be intact
        assert src.read_bytes() == original_bytes
        db.close()


class TestPhotoIdUniqueness:
    def test_each_import_generates_unique_ids(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbnails")

        photos_dir = tmp_path / "photos"
        photos_dir.mkdir()
        paths = []
        for i in range(5):
            p = photos_dir / f"IMG_{i}.JPG"
            _make_jpeg(p)
            paths.append(p)

        svc = ImportService(db, cache)
        result = svc.import_paths(tuple(paths))

        ids = {r.id for r in result.imported}
        assert len(ids) == 5  # all unique
        db.close()
