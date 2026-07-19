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
    def test_duplicate_is_skipped_source_intact(self, tmp_path: Path):
        """Duplicate import → skipped, source untouched, first thumbnail intact."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original_bytes = src.read_bytes()

        svc = ImportService(db, cache)
        r1 = svc.import_paths((src,))
        assert len(r1.imported) == 1

        first_thumb = r1.imported[0].thumbnail_cache_path
        assert first_thumb.exists()

        r2 = svc.import_paths((src,))
        assert len(r2.skipped) == 1
        assert len(r2.imported) == 0

        # Source photo must be intact
        assert src.read_bytes() == original_bytes
        # First thumbnail must still exist
        assert first_thumb.exists()
        db.close()

    def test_db_insert_failure_cleans_thumbnail(self, tmp_path: Path):
        """When DB insert raises after thumbnail creation, the new thumbnail
        is deleted, source is untouched, and the photo goes to failures."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original_bytes = src.read_bytes()

        # Also create a pre-existing thumbnail from a prior import
        existing_thumb_dir = cache_root
        existing_thumb_dir.mkdir(parents=True, exist_ok=True)
        existing_thumb = existing_thumb_dir / "existing.jpg"
        _make_jpeg(existing_thumb, 100, 100)

        # Spy DB that raises on insert_photo
        calls = []

        class SpyDB:
            def __init__(self, real_db):
                self._real = real_db

            def list_photos(self):
                return self._real.list_photos()

            def insert_photo(self, record):
                calls.append(("insert", record.id))
                raise RuntimeError("simulated DB write failure")

            def close(self):
                self._real.close()

        spy_db = SpyDB(db)
        svc = ImportService(spy_db, cache)
        result = svc.import_paths((src,))

        # Must be in failures
        assert len(result.failures) == 1
        assert len(result.imported) == 0
        assert len(result.skipped) == 0

        # Source must be intact
        assert src.read_bytes() == original_bytes

        # The thumbnail that was created during the failed import must be gone
        # We can't know the exact photo_id, but verify no new thumbnails
        # exist beyond the pre-existing one
        thumb_files = list(cache_root.glob("*.jpg"))
        # Only the pre-existing thumbnail should remain
        assert len(thumb_files) == 1
        assert thumb_files[0].name == "existing.jpg"

        # The existing thumbnail must be untouched
        assert existing_thumb.exists()

        db.close()

    def test_thumbnail_create_failure_adds_to_failures(self, tmp_path: Path):
        """When thumbnail creation raises, the photo goes to failures,
        source is untouched, and we continue to the next photo."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        src1 = tmp_path / "good.JPG"
        src2 = tmp_path / "bad_thumb.JPG"
        _make_jpeg(src1)
        _make_jpeg(src2)
        original1 = src1.read_bytes()
        original2 = src2.read_bytes()

        # Create a real cache and wrap it with a spy that fails on create
        # for a specific source path
        real_create = cache.create
        fail_path = src2.resolve()

        def failing_create(photo_id, source_path):
            if source_path.resolve() == fail_path:
                # Simulate partial write: create a dummy file first
                thumb = cache_root / f"{photo_id}.jpg"
                thumb.parent.mkdir(parents=True, exist_ok=True)
                thumb.write_bytes(b"partial")
                raise OSError("simulated thumbnail write failure")
            return real_create(photo_id, source_path)

        cache.create = failing_create  # type: ignore[method-assign]

        svc = ImportService(db, cache)
        result = svc.import_paths((src1, src2))

        # src1 should succeed
        assert len(result.imported) == 1
        # src2 should be in failures
        assert len(result.failures) == 1
        assert "缩略图" in result.failures[0].reason

        # Both sources intact
        assert src1.read_bytes() == original1
        assert src2.read_bytes() == original2

        # Only 1 record in DB
        assert len(db.list_photos()) == 1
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
