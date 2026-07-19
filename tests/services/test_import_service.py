import sqlite3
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

        # Pre-existing thumbnail from a prior import
        existing_thumb_dir = cache_root
        existing_thumb_dir.mkdir(parents=True, exist_ok=True)
        existing_thumb = existing_thumb_dir / "existing.jpg"
        _make_jpeg(existing_thumb, 100, 100)
        original_thumb_bytes = existing_thumb.read_bytes()

        class SpyDB:
            def __init__(self, real_db):
                self._real = real_db

            def list_photos(self):
                return self._real.list_photos()

            def insert_photo(self, record):
                raise RuntimeError("simulated DB write failure")

            def close(self):
                self._real.close()

        spy_db = SpyDB(db)
        svc = ImportService(spy_db, cache)
        result = svc.import_paths((src,))

        assert len(result.failures) == 1
        assert len(result.imported) == 0
        assert len(result.skipped) == 0
        assert src.read_bytes() == original_bytes

        # Only the pre-existing thumbnail should remain, bytes unchanged
        thumb_files = list(cache_root.glob("*.jpg"))
        assert len(thumb_files) == 1
        assert thumb_files[0].name == "existing.jpg"
        assert existing_thumb.read_bytes() == original_thumb_bytes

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

        real_create = cache.create
        fail_path = src2.resolve()
        partial_files: list[Path] = []

        def failing_create(photo_id, source_path):
            if source_path.resolve() == fail_path:
                thumb = cache_root / f"{photo_id}.jpg"
                thumb.parent.mkdir(parents=True, exist_ok=True)
                thumb.write_bytes(b"partial")
                partial_files.append(thumb)
                raise OSError("simulated thumbnail write failure")
            return real_create(photo_id, source_path)

        cache.create = failing_create  # type: ignore[method-assign]

        svc = ImportService(db, cache)
        result = svc.import_paths((src1, src2))

        assert len(result.imported) == 1
        assert len(result.failures) == 1
        assert "缩略图" in result.failures[0].reason

        # Partial thumbnail must be deleted
        assert len(partial_files) == 1
        assert not partial_files[0].exists(), "partial thumbnail was not cleaned up"

        # Both sources intact
        assert src1.read_bytes() == original1
        assert src2.read_bytes() == original2

        # Only 1 record in DB
        assert len(db.list_photos()) == 1
        db.close()

    def test_failed_photo_before_successful_still_imports_rest(self, tmp_path: Path):
        """A failed photo (position 0) must not prevent subsequent photos from importing."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        bad = tmp_path / "bad.jpg"
        good1 = tmp_path / "good1.JPG"
        good2 = tmp_path / "good2.JPG"
        _make_corrupted(bad)
        _make_jpeg(good1)
        _make_jpeg(good2)

        svc = ImportService(db, cache)
        result = svc.import_paths((bad, good1, good2))

        assert len(result.failures) == 1
        assert result.failures[0].path == bad.resolve()
        assert len(result.imported) == 2
        assert len(db.list_photos()) == 2
        db.close()

    def test_delete_fails_does_not_escape_import_paths(self, tmp_path: Path):
        """When cache.create fails AND cache.delete also raises, the exception
        must not escape; subsequent photos must still be processed."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        bad_thumb = tmp_path / "bad_thumb.JPG"
        good = tmp_path / "good.JPG"
        _make_jpeg(bad_thumb)
        _make_jpeg(good)
        original_bad = bad_thumb.read_bytes()
        original_good = good.read_bytes()

        fail_path = bad_thumb.resolve()
        real_create = cache.create

        def failing_create(photo_id, source_path):
            if source_path.resolve() == fail_path:
                raise OSError("simulated create failure")
            return real_create(photo_id, source_path)

        cache.create = failing_create  # type: ignore[method-assign]

        # Make delete raise for any call
        def failing_delete(photo_id):
            raise PermissionError("simulated delete failure")

        cache.delete = failing_delete  # type: ignore[method-assign]

        svc = ImportService(db, cache)
        # Must not raise
        result = svc.import_paths((bad_thumb, good))

        # bad_thumb → failures, good → imported
        assert len(result.failures) == 1
        reason = result.failures[0].reason
        assert "缩略图创建失败" in reason
        assert "simulated create failure" in reason
        assert "清理异常" in reason
        assert "simulated delete failure" in reason
        assert len(result.imported) == 1
        assert result.imported[0].source_path == good.resolve()

        # Both sources intact
        assert bad_thumb.read_bytes() == original_bad
        assert good.read_bytes() == original_good

        # Only good photo in DB
        assert len(db.list_photos()) == 1
        db.close()

    def test_db_fail_and_delete_fail_does_not_escape(self, tmp_path: Path):
        """When DB insert fails AND cache.delete also raises, the exception
        must not escape; subsequent photos must still be processed."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        bad_db = tmp_path / "bad_db.JPG"
        good = tmp_path / "good.JPG"
        _make_jpeg(bad_db)
        _make_jpeg(good)
        original_bad = bad_db.read_bytes()
        original_good = good.read_bytes()

        fail_path = bad_db.resolve()

        class SpyDB:
            def __init__(self, real_db):
                self._real = real_db

            def list_photos(self):
                return self._real.list_photos()

            def insert_photo(self, record):
                if record.source_path == fail_path:
                    raise RuntimeError("simulated DB write failure")
                return self._real.insert_photo(record)

            def close(self):
                self._real.close()

        # Make delete raise
        def failing_delete(photo_id):
            raise PermissionError("simulated delete failure")

        cache.delete = failing_delete  # type: ignore[method-assign]

        spy_db = SpyDB(db)
        svc = ImportService(spy_db, cache)
        # Must not raise
        result = svc.import_paths((bad_db, good))

        # bad_db → failures with both original and cleanup errors
        assert len(result.failures) == 1
        reason = result.failures[0].reason
        assert "数据库写入失败" in reason
        assert "simulated DB write failure" in reason
        assert "清理异常" in reason
        assert "simulated delete failure" in reason
        # good → imported
        assert len(result.imported) == 1
        assert result.imported[0].source_path == good.resolve()

        # Both sources intact
        assert bad_db.read_bytes() == original_bad
        assert good.read_bytes() == original_good
        db.close()

    def test_partial_thumb_failure_before_successful(self, tmp_path: Path):
        """Partial-thumbnail failure as first photo: goes to failures,
        partial file deleted, subsequent photo succeeds, all sources intact."""
        db = Database.open(tmp_path / "ledger.db")
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        bad_thumb = tmp_path / "bad_thumb.JPG"
        good = tmp_path / "good.JPG"
        _make_jpeg(bad_thumb)
        _make_jpeg(good)
        original_bad = bad_thumb.read_bytes()
        original_good = good.read_bytes()

        fail_path = bad_thumb.resolve()
        real_create = cache.create
        partial_files: list[Path] = []

        def failing_create(photo_id, source_path):
            if source_path.resolve() == fail_path:
                thumb = cache_root / f"{photo_id}.jpg"
                thumb.parent.mkdir(parents=True, exist_ok=True)
                thumb.write_bytes(b"partial")
                partial_files.append(thumb)
                raise OSError("simulated thumbnail write failure")
            return real_create(photo_id, source_path)

        cache.create = failing_create  # type: ignore[method-assign]

        svc = ImportService(db, cache)
        # bad_thumb is FIRST, good is second
        result = svc.import_paths((bad_thumb, good))

        # (a) First photo in failures
        assert len(result.failures) == 1
        assert "缩略图" in result.failures[0].reason
        assert result.failures[0].path == fail_path
        # (b) Partial thumbnail deleted
        assert len(partial_files) == 1
        assert not partial_files[0].exists(), "partial thumbnail not cleaned up"
        # (c) Second photo imported + in DB
        assert len(result.imported) == 1
        assert result.imported[0].source_path == good.resolve()
        assert len(db.list_photos()) == 1
        # (d) All source bytes unchanged
        assert bad_thumb.read_bytes() == original_bad
        assert good.read_bytes() == original_good
        db.close()

    def test_integrity_error_with_delete_fail_goes_to_failures(self, tmp_path: Path):
        """IntegrityError + cache.delete failure → failures (not skipped),
        reason contains both errors, subsequent photo still succeeds."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        first_src = tmp_path / "first.JPG"
        second_src = tmp_path / "second.JPG"
        _make_jpeg(first_src)
        _make_jpeg(second_src)
        original_first = first_src.read_bytes()
        original_second = second_src.read_bytes()

        # Pre-existing thumbnail that must survive
        existing_thumb = cache_root / "existing.jpg"
        cache_root.mkdir(parents=True, exist_ok=True)
        _make_jpeg(existing_thumb, 100, 100)
        original_thumb_bytes = existing_thumb.read_bytes()

        # Spy DB: list_photos hides the duplicate so Python check passes,
        # but insert_photo raises IntegrityError to exercise the DB branch.
        duplicate_path = first_src.resolve()

        class SpyDB:
            def __init__(self, real_db):
                self._real = real_db

            def list_photos(self):
                # Return real photos but hide only the duplicate to bypass
                # the Python-level check.  Other records (second photo)
                # are returned normally so the re-read loop finds them.
                return [
                    r for r in self._real.list_photos()
                    if r.source_path != duplicate_path
                ]

            def insert_photo(self, record):
                if record.source_path == duplicate_path:
                    raise sqlite3.IntegrityError(
                        "UNIQUE constraint failed: photos.source_path"
                    )
                return self._real.insert_photo(record)

            def close(self):
                self._real.close()

        # Make delete fail too
        def failing_delete(photo_id):
            raise PermissionError("simulated delete failure")

        cache.delete = failing_delete  # type: ignore[method-assign]

        spy_db = SpyDB(db)
        svc = ImportService(spy_db, cache)
        r2 = svc.import_paths((first_src, second_src))

        # (a) First goes to failures, not skipped; reason contains full original error
        assert len(r2.failures) == 1
        assert len(r2.skipped) == 0
        reason = r2.failures[0].reason
        assert "唯一冲突" in reason
        assert "UNIQUE constraint failed: photos.source_path" in reason
        assert "清理异常" in reason
        assert "simulated delete failure" in reason
        # (b & c) Second photo succeeds
        assert len(r2.imported) == 1
        assert r2.imported[0].source_path == second_src.resolve()
        # (d) Sources unchanged
        assert first_src.read_bytes() == original_first
        assert second_src.read_bytes() == original_second
        # Existing thumbnail bytes unchanged
        assert existing_thumb.read_bytes() == original_thumb_bytes
        db.close()

    def test_integrity_error_with_successful_cleanup_is_skipped(self, tmp_path: Path):
        """IntegrityError + cache.delete success → skipped (not failures),
        new thumbnail deleted, subsequent photo succeeds, sources intact."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        first_src = tmp_path / "first.JPG"
        second_src = tmp_path / "second.JPG"
        _make_jpeg(first_src)
        _make_jpeg(second_src)
        original_first = first_src.read_bytes()
        original_second = second_src.read_bytes()

        duplicate_path = first_src.resolve()
        created_thumbs: list[Path] = []
        real_create = cache.create

        # Wrap create to capture the thumbnail path for the duplicate photo
        def tracking_create(photo_id, source_path):
            thumb = real_create(photo_id, source_path)
            if source_path.resolve() == duplicate_path:
                created_thumbs.append(thumb)
            return thumb

        cache.create = tracking_create  # type: ignore[method-assign]

        class SpyDB:
            def __init__(self, real_db):
                self._real = real_db

            def list_photos(self):
                # Hide the duplicate to bypass Python-level check
                return [
                    r for r in self._real.list_photos()
                    if r.source_path != duplicate_path
                ]

            def insert_photo(self, record):
                if record.source_path == duplicate_path:
                    raise sqlite3.IntegrityError(
                        "UNIQUE constraint failed: photos.source_path"
                    )
                return self._real.insert_photo(record)

            def close(self):
                self._real.close()

        spy_db = SpyDB(db)
        svc = ImportService(spy_db, cache)
        r2 = svc.import_paths((first_src, second_src))

        # First must be skipped, not failure (cleanup succeeded)
        assert len(r2.skipped) == 1
        assert len(r2.failures) == 0
        # The new thumbnail created during this attempt must be deleted
        assert len(created_thumbs) == 1
        assert not created_thumbs[0].exists(), (
            "thumbnail from integrity-error attempt was not cleaned up"
        )
        # Second photo succeeds
        assert len(r2.imported) == 1
        assert r2.imported[0].source_path == second_src.resolve()
        assert len(db.list_photos()) == 1
        # All source bytes unchanged
        assert first_src.read_bytes() == original_first
        assert second_src.read_bytes() == original_second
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
