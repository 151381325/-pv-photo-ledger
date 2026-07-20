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


def _make_photo(id: str, source: Path, thumb: Path, **kw) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name=kw.get("project_name", "测试项目"),
        area=kw.get("area", "A区"),
        array_name=kw.get("array_name", "1号方阵"),
        process=kw.get("process", "基础施工"),
        contractor="", description="",
        original_file_name=source.name,
        file_size=source.stat().st_size,
        width=20, height=20,
        source_path=source,
        thumbnail_cache_path=thumb,
    )


class TestArchiveHappyPath:
    def test_copies_photo_to_archive(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        original = src.read_bytes()
        thumb = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, thumb))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        r = svc.archive((db.list_photos()[0],), archive_root)
        assert len(r.succeeded) == 1
        assert len(r.failed) == 0
        assert len(r.unexecuted) == 0
        assert src.read_bytes() == original

    def test_second_archive_appends_02(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "IMG.JPG"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, thumb))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        svc = ArchiveService(lambda: Database.open(db_path))
        d1 = svc.archive((db.list_photos()[0],), archive_root).succeeded[0].destination
        p2 = Database.open(db_path).list_photos()[0]
        d2 = svc.archive((p2,), archive_root).succeeded[0].destination
        assert d2 != d1
        assert "_02" in d2.stem


class TestArchiveRootValidation:
    def test_root_not_exist_returns_error(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, thumb))
        svc = ArchiveService(lambda: Database.open(tmp_path / "ledger.db"))
        r = svc.archive((db.list_photos()[0],), tmp_path / "no-dir")
        assert len(r.succeeded) == 0
        assert len(r.failed) >= 1
        assert "不存在" in r.failed[0].reason

    def test_does_not_auto_create_root(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, thumb))
        auto_root = tmp_path / "should-not-exist"
        ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0],), auto_root,
        )
        assert not auto_root.exists()


class TestSourceErrorItemOnly:
    def test_missing_source_fails_item_continues(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src1 = tmp_path / "good.jpg"
        _make_jpeg(src1)
        t1 = cache.create("p1", src1)
        t2 = cache.create("p2", src1)
        db.insert_photo(_make_photo("p1", src1, t1))
        db.insert_photo(PhotoRecord(
            id="p2", sequence=2, captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="gone.jpg",
            file_size=0, width=20, height=20,
            source_path=tmp_path / "gone.jpg", thumbnail_cache_path=t2,
        ))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0], db.list_photos()[1]), archive_root,
        )
        assert len(r.succeeded) == 1
        assert len(r.failed) == 1
        assert not r.stopped_early


class TestTargetFatalError:
    def test_dest_permission_error_stops_batch(self, tmp_path: Path, monkeypatch):
        """Second photo's destination PermissionError → stopped, third unexecuted."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        photos = []
        for i in range(3):
            src = tmp_path / f"g{i}.jpg"
            _make_jpeg(src)
            t = cache.create(f"p{i}", src)
            db.insert_photo(_make_photo(f"p{i}", src, t, process=f"P{i}"))
            photos.append(db.list_photos()[-1])

        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import shutil
        orig = shutil.copy2
        calls = [0]

        def fail_2nd(src, dst):
            calls[0] += 1
            if calls[0] == 2:
                raise PermissionError("simulated dest error")
            return orig(src, dst)

        monkeypatch.setattr(shutil, "copy2", fail_2nd)
        svc = ArchiveService(lambda: Database.open(db_path))
        r = svc.archive(tuple(photos), archive_root)

        assert len(r.succeeded) == 1
        assert len(r.failed) == 1
        assert len(r.unexecuted) == 1
        assert r.stopped_early

        # First archived, others PENDING
        recs = {x.id: x for x in Database.open(db_path).list_photos()}
        assert recs["p0"].archive_status == ArchiveStatus.ARCHIVED
        assert recs["p1"].archive_status == ArchiveStatus.PENDING
        assert recs["p2"].archive_status == ArchiveStatus.PENDING

    def test_enospc_stops_batch(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        photos = []
        for i in range(3):
            src = tmp_path / f"g{i}.jpg"
            _make_jpeg(src)
            t = cache.create(f"p{i}", src)
            db.insert_photo(_make_photo(f"p{i}", src, t))
            photos.append(db.list_photos()[-1])
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import errno
        import shutil
        orig = shutil.copy2
        calls = [0]

        def fail_2nd(src, dst):
            calls[0] += 1
            if calls[0] == 2:
                e = OSError("no space")
                e.errno = errno.ENOSPC
                raise e
            return orig(src, dst)

        monkeypatch.setattr(shutil, "copy2", fail_2nd)
        r = ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)
        assert len(r.succeeded) == 1
        assert len(r.failed) == 1
        assert len(r.unexecuted) == 1
        assert r.stopped_early


class TestSizeMismatch:
    def test_size_mismatch_fails_no_db_update(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import shutil
        orig = shutil.copy2

        def truncated_copy(s, d):
            orig(s, d)
            # Truncate destination to simulate mismatch
            with open(d, "wb") as f:
                f.write(b"x")

        monkeypatch.setattr(shutil, "copy2", truncated_copy)
        r = ArchiveService(lambda: Database.open(db_path)).archive(
            (db.list_photos()[0],), archive_root,
        )
        assert len(r.succeeded) == 0
        assert len(r.failed) == 1
        assert "大小不一致" in r.failed[0].reason
        # destination path preserved for manual handling
        assert r.failed[0].destination.exists()
        # DB not updated
        assert Database.open(db_path).list_photos()[0].archive_status == ArchiveStatus.PENDING

    def test_failed_destination_not_deleted(self, tmp_path: Path, monkeypatch):
        """After size-mismatch failure, destination file still exists (not deleted)."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import shutil
        orig = shutil.copy2

        def truncated_copy(s, d):
            orig(s, d)
            with open(d, "wb") as f:
                f.write(b"")

        monkeypatch.setattr(shutil, "copy2", truncated_copy)
        r = ArchiveService(lambda: Database.open(db_path)).archive(
            (db.list_photos()[0],), archive_root,
        )
        assert len(r.failed) == 1
        dest = r.failed[0].destination
        assert dest.exists(), "destination must be kept for manual handling"


class TestDbFailure:
    def test_db_factory_failure_returns_structured_error(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        def bad_factory():
            raise RuntimeError("db connection failed")

        r = ArchiveService(bad_factory).archive((db.list_photos()[0],), archive_root)
        assert len(r.succeeded) == 0
        assert len(r.failed) == 1
        assert "数据库" in r.failed[0].reason

    def test_update_archive_info_failure_preserves_prior_success(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        photos = []
        for i in range(3):
            src = tmp_path / f"g{i}.jpg"
            _make_jpeg(src)
            t = cache.create(f"p{i}", src)
            db.insert_photo(_make_photo(f"p{i}", src, t))
            photos.append(db.list_photos()[-1])
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        # Make update_archive_info fail for the second photo
        from app.db.database import Database as DB
        orig_update = DB.update_archive_info
        calls = [0]

        def fail_2nd(self, *a, **kw):
            calls[0] += 1
            if calls[0] == 2:
                raise RuntimeError("simulated db update error")
            return orig_update(self, *a, **kw)

        monkeypatch.setattr(DB, "update_archive_info", fail_2nd)
        r = ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)

        assert len(r.succeeded) == 2  # first and third succeed
        assert len(r.failed) == 1  # second fails on DB update
        assert r.failed[0].photo_id == "p1"


class TestSourceBytesAlwaysIntact:
    def test_all_sources_unchanged(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        originals = {}
        photos = []
        for i in range(2):
            src = tmp_path / f"g{i}.jpg"
            _make_jpeg(src)
            originals[f"p{i}"] = src.read_bytes()
            t = cache.create(f"p{i}", src)
            db.insert_photo(_make_photo(f"p{i}", src, t))
            photos.append(db.list_photos()[-1])
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import shutil
        orig = shutil.copy2
        calls = [0]

        def fail_1st(s, d):
            calls[0] += 1
            if calls[0] == 1:
                raise PermissionError("simulated")
            return orig(s, d)

        monkeypatch.setattr(shutil, "copy2", fail_1st)
        ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)

        for pid, orig_bytes in originals.items():
            src = tmp_path / f"g{pid[1:]}.jpg"
            assert src.read_bytes() == orig_bytes
