import contextlib
import os
import threading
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
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0],), tmp_path / "no-dir",
        )
        assert len(r.succeeded) == 0
        assert len(r.failed) >= 1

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

    def test_root_is_file_not_dir_returns_error(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "x.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        file_root = tmp_path / "file.txt"
        file_root.write_text("not a dir")
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0],), file_root,
        )
        assert len(r.succeeded) == 0
        assert len(r.failed) >= 1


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

    def test_source_permission_error_fails_item_continues(self, tmp_path: Path, monkeypatch):
        """Source PermissionError at copy2 → item failure only, batch continues."""
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src1 = tmp_path / "good.jpg"
        src2 = tmp_path / "bad.jpg"
        _make_jpeg(src1)
        _make_jpeg(src2)
        original1 = src1.read_bytes()
        original2 = src2.read_bytes()
        t1 = cache.create("p1", src1)
        t2 = cache.create("p2", src2)
        db.insert_photo(_make_photo("p1", src1, t1))
        db.insert_photo(_make_photo("p2", src2, t2))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import errno
        import shutil
        orig = shutil.copy2

        def fail_on_src2(s, d):
            if Path(str(s)).resolve() == src2.resolve():
                e = PermissionError(errno.EACCES, "denied", str(s))
                e.filename = str(s)
                raise e
            return orig(s, d)

        monkeypatch.setattr(shutil, "copy2", fail_on_src2)
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            tuple(db.list_photos()), archive_root,
        )
        assert len(r.succeeded) == 1, "first photo must succeed"
        assert len(r.failed) == 1, "second photo must fail"
        assert not r.stopped_early, "source error must NOT stop batch"
        assert "权限" in r.failed[0].reason
        assert src1.read_bytes() == original1
        assert src2.read_bytes() == original2


class TestCopy2SourceVsDest:
    def test_dest_permission_error_stops_batch(self, tmp_path: Path, monkeypatch):
        """Destination PermissionError at copy2 → fatal, remaining unexecuted."""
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

        def fail_2nd(s, d):
            calls[0] += 1
            if calls[0] == 2:
                e = PermissionError("dest denied")
                e.filename = str(d)
                raise e
            return orig(s, d)

        monkeypatch.setattr(shutil, "copy2", fail_2nd)
        r = ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)
        assert len(r.succeeded) == 1
        assert len(r.failed) == 1
        assert len(r.unexecuted) == 1
        assert r.stopped_early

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

        def fail_2nd(s, d):
            calls[0] += 1
            if calls[0] == 2:
                e = OSError("no space")
                e.errno = errno.ENOSPC
                raise e
            return orig(s, d)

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
            with open(d, "wb") as f:
                f.write(b"x")

        monkeypatch.setattr(shutil, "copy2", truncated_copy)
        r = ArchiveService(lambda: Database.open(db_path)).archive(
            (db.list_photos()[0],), archive_root,
        )
        assert len(r.succeeded) == 0
        assert len(r.failed) == 1
        assert "大小不一致" in r.failed[0].reason
        assert r.failed[0].destination.exists()
        assert Database.open(db_path).list_photos()[0].archive_status == ArchiveStatus.PENDING

    def test_failed_destination_not_deleted(self, tmp_path: Path, monkeypatch):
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
        assert r.failed[0].destination.exists()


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
        r = ArchiveService(lambda: (_ for _ in ()).throw(RuntimeError("db fail"))).archive(
            (db.list_photos()[0],), archive_root,
        )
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

        from app.db.database import Database as DB
        orig_update = DB.update_archive_info
        calls = [0]

        def fail_2nd(self, *a, **kw):
            calls[0] += 1
            if calls[0] == 2:
                raise RuntimeError("update failed")
            return orig_update(self, *a, **kw)

        monkeypatch.setattr(DB, "update_archive_info", fail_2nd)
        r = ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)
        assert len(r.succeeded) == 2
        assert len(r.failed) == 1
        assert r.failed[0].photo_id == "p1"


class TestDbCloseWarnings:
    def test_close_failure_produces_warning_not_failure(self, tmp_path: Path, monkeypatch):
        """db.close() failure → item still succeeded, warning emitted."""
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        from app.db.database import Database as DB

        def failing_close(self):
            raise OSError("close failure")

        monkeypatch.setattr(DB, "close", failing_close)
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0],), archive_root,
        )
        assert len(r.succeeded) == 1, "close failure must not fail the item"
        assert len(r.failed) == 0
        assert len(r.warnings) == 1
        assert "关闭" in r.warnings[0]

    def test_update_and_close_both_fail(self, tmp_path: Path, monkeypatch):
        db = Database.open(tmp_path / "ledger.db")
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        from app.db.database import Database as DB

        def fail_update(self, *a, **kw):
            raise RuntimeError("update fail")

        def fail_close(self):
            raise OSError("close fail")

        monkeypatch.setattr(DB, "update_archive_info", fail_update)
        monkeypatch.setattr(DB, "close", fail_close)
        r = ArchiveService(lambda: Database.open(tmp_path / "ledger.db")).archive(
            (db.list_photos()[0],), archive_root,
        )
        assert len(r.failed) == 1
        assert len(r.warnings) == 0, "close error must not duplicate as warning"
        assert "update fail" in r.failed[0].reason
        assert "close fail" in r.failed[0].reason


class TestConcurrentArchive:
    def test_two_threads_produce_original_and_02(self, tmp_path: Path, monkeypatch):
        """Two concurrent archives with same candidate → {original, _02}, byte-identical."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        from PIL import Image as PILImg
        src_a = tmp_path / "a.jpg"
        src_b = tmp_path / "b.jpg"
        PILImg.new("RGB", (20, 20), color=(255, 0, 0)).save(src_a)
        PILImg.new("RGB", (20, 20), color=(0, 255, 0)).save(src_b)
        bytes_a = src_a.read_bytes()
        bytes_b = src_b.read_bytes()
        assert bytes_a != bytes_b
        expected_bytes_by_id = {"pa": bytes_a, "pb": bytes_b}
        orig_bytes = {"pa": bytes_a, "pb": bytes_b, "src_a": bytes_a, "src_b": bytes_b}

        thumb_a = cache.create("pa", src_a)
        thumb_b = cache.create("pb", src_b)
        pa = _make_photo("pa", src_a, thumb_a, process="P", area="X", array_name="Y")
        pb = _make_photo("pb", src_b, thumb_b, process="P", area="X", array_name="Y")
        db.insert_photo(pa)
        db.insert_photo(pb)
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        results: dict[str, tuple] = {}
        barrier = threading.Barrier(2, timeout=10)

        import shutil
        orig_copy2 = shutil.copy2

        def synced_copy2(src, dst):
            """Both threads rendezvous inside copy2 to ensure concurrent claims."""
            barrier.wait()
            return orig_copy2(src, dst)

        monkeypatch.setattr(shutil, "copy2", synced_copy2)

        photos = tuple(db.list_photos())
        assert {p.id for p in photos} == {"pa", "pb"}

        def do_archive(photo):
            svc = ArchiveService(lambda: Database.open(db_path))
            r = svc.archive((photo,), archive_root)
            results[photo.id] = (r, expected_bytes_by_id[photo.id])

        t1 = threading.Thread(target=do_archive, args=(photos[0],))
        t2 = threading.Thread(target=do_archive, args=(photos[1],))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert len(results) == 2
        assert not t1.is_alive()
        assert not t2.is_alive()

        names = set()
        for pid, (r, expected) in results.items():
            assert len(r.succeeded) == 1, f"{pid} must succeed"
            dest = r.succeeded[0].destination
            names.add(dest.name)
            assert dest.read_bytes() == expected, f"{pid} bytes mismatch"
            assert r.failed == ()
            assert r.unexecuted == ()

        # Build expected names from build_relative_path
        from app.services.file_naming import build_relative_path
        base_rel = build_relative_path(photos[0])
        base_name = base_rel.name
        stem = base_rel.stem
        suffix = base_rel.suffix
        expected = {base_name, f"{stem}_02{suffix}"}
        assert names == expected, f"expected {expected}, got {names}"

        # All source bytes unchanged
        assert src_a.read_bytes() == orig_bytes["src_a"]
        assert src_b.read_bytes() == orig_bytes["src_b"]


class TestClaimCloseFailureInService:
    def test_copy_and_db_success_claim_close_failure_warns(self, tmp_path: Path, monkeypatch):
        """Copy+DB succeed, Claim close fails → 1 succeeded, 0 failed, 1 warning."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "g.jpg"
        _make_jpeg(src)
        t = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, t))
        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        import app.services.file_naming as fn_mod
        orig_close = os.close
        saved_fds: list[int] = []

        def fail_close(fd):
            saved_fds.append(fd)
            raise OSError("simulated claim close failure")

        monkeypatch.setattr(fn_mod.os, "close", fail_close)
        try:
            r = ArchiveService(lambda: Database.open(db_path)).archive(
                (db.list_photos()[0],), archive_root,
            )
            assert len(r.succeeded) == 1, "must succeed despite close failure"
            assert len(r.failed) == 0, "close failure must not create duplicate failed"
            assert len(r.warnings) == 1
            assert "关闭" in r.warnings[0]
        finally:
            for fd in saved_fds:
                with contextlib.suppress(OSError):
                    orig_close(fd)

    def test_business_fail_and_claim_close_fail_no_duplicate(self, tmp_path: Path, monkeypatch):
        """Business failure + claim close failure → 1 failed only, no duplicate."""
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

        import app.services.file_naming as fn_mod
        orig_close = os.close
        saved_fds: list[int] = []

        def fail_close(fd):
            saved_fds.append(fd)
            raise OSError("claim close failure")

        def fail_copy2(s, d):
            raise OSError("simulated copy failure")

        monkeypatch.setattr(fn_mod.os, "close", fail_close)
        monkeypatch.setattr(shutil, "copy2", fail_copy2)
        try:
            r = ArchiveService(lambda: Database.open(db_path)).archive(
                (db.list_photos()[0],), archive_root,
            )
            assert len(r.failed) == 1, "must have exactly 1 failed"
            assert len(r.succeeded) == 0
            assert len(r.unexecuted) == 0
            # Claim close error must be in either failed.reason or batch warnings
            close_in_reason = "关闭" in r.failed[0].reason
            close_in_warnings = any("关闭" in w for w in r.warnings)
            assert close_in_reason or close_in_warnings, (
                "claim close error not found in reason or warnings"
            )
            # All photo_ids must be disjoint
            succeeded_ids = {i.photo_id for i in r.succeeded}
            failed_ids = {i.photo_id for i in r.failed}
            unexec_ids = {i.photo_id for i in r.unexecuted}
            assert not (succeeded_ids & failed_ids)
            assert not (succeeded_ids & unexec_ids)
            assert not (failed_ids & unexec_ids)
        finally:
            for fd in saved_fds:
                with contextlib.suppress(OSError):
                    orig_close(fd)


class TestStaticSafety:
    def test_no_banned_calls_in_archive_service(self):
        import app.services.archive_service as svc_mod
        source = __import__("inspect").getsource(svc_mod)
        banned = ["unlink", ".remove(", "shutil.move", ".rename(", "os.remove"]
        for pattern in banned:
            assert pattern not in source, f"Banned: {pattern}"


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
                raise PermissionError("x")
            return orig(s, d)

        monkeypatch.setattr(shutil, "copy2", fail_1st)
        ArchiveService(lambda: Database.open(db_path)).archive(tuple(photos), archive_root)
        for pid, orig_bytes in originals.items():
            src = tmp_path / f"g{pid[1:]}.jpg"
            assert src.read_bytes() == orig_bytes
