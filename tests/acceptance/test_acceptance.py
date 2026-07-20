"""自动化验收测试 — 端到端验证核心流程。

创建真实测试照片 → 导入 → 编辑 → 筛选 → 持久化 → 归档 → Excel导出。
不依赖 GUI，所有操作通过 app 服务层完成。
"""
import hashlib
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
from PIL import Image

from app.db.database import Database
from app.domain.models import PhotoPatch
from app.services.archive_service import ArchiveService
from app.services.excel_export import build_workbook, save_workbook_exclusive
from app.services.import_service import ImportService
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.ledger_filters import LedgerFilters, filter_photos


def test_acceptance_end_to_end(tmp_path: Path):
    photos_dir = tmp_path / "source_photos"
    photos_dir.mkdir()
    archive_root = tmp_path / "archive"
    export_path = tmp_path / "export.xlsx"

    # ---- 1. 创建测试照片 (20张, 含 EXIF) ----
    photo_files = []
    base_time = datetime(2026, 7, 15, 8, 0, 0)
    for i in range(20):
        fname = photos_dir / f"DSC_{i:04d}.JPG"
        r, g, b = (i * 37) % 256, (i * 73) % 256, (i * 113) % 256
        img = Image.new("RGB", (4000, 3000), color=(r, g, b))
        exif = img.getexif()
        t = base_time + timedelta(hours=i // 3, minutes=(i % 3) * 20)
        exif[0x9003] = t.strftime("%Y:%m:%d %H:%M:%S")
        img.save(fname, "JPEG", exif=exif.tobytes())
        photo_files.append(fname)

    # ---- 2. 批量导入 ----
    db = Database.open(tmp_path / "pv-photo-ledger.db")
    cache = ThumbnailCache(tmp_path / "thumbnails")
    svc = ImportService(db, cache)
    result = svc.import_paths(tuple(photo_files))
    assert len(result.imported) == 20
    assert len(result.failures) == 0
    exif_count = sum(1 for r in result.imported if r.captured_at_source.value == "exif")
    assert exif_count == 20, f"EXIF 应全部读取, 实际 {exif_count}"

    # ---- 3. 编辑台账 ----
    ids = [r.id for r in result.imported[:10]]
    db.batch_update(ids, PhotoPatch(
        project_name="毛坝子光伏项目", area="A区",
        array_name="1号方阵", process="基础施工",
        contractor="某某建设",
    ))
    target = result.imported[5]
    db.update_photo(target.id, PhotoPatch(description="桩基浇筑完成", notes="需补拍远景"))
    photos = db.list_photos()
    for ph in photos[:5]:
        assert ph.project_name == "毛坝子光伏项目"
    edited = [r for r in photos if r.id == target.id][0]
    assert edited.description == "桩基浇筑完成"

    # ---- 4. 筛选 ----
    all_photos = tuple(db.list_photos())
    f1 = filter_photos(all_photos, LedgerFilters(project_name="毛坝子光伏项目"))
    assert len(f1) == 10
    f2 = filter_photos(all_photos, LedgerFilters(keyword="桩基"))
    assert len(f2) == 1

    # ---- 5. 关闭重开持久化 ----
    db.close()
    db2 = Database.open(tmp_path / "pv-photo-ledger.db")
    reopened = db2.list_photos()
    assert len(reopened) == 20
    assert reopened[0].project_name == "毛坝子光伏项目"

    # ---- 6. 归档（含源照片哈希不变验证）----
    archive_root.mkdir(parents=True)
    arch_svc = ArchiveService(lambda: Database.open(tmp_path / "pv-photo-ledger.db"))
    to_archive = filter_photos(tuple(reopened), LedgerFilters(project_name="毛坝子光伏项目"))

    # 归档前计算源照片哈希
    src_hash_before = {}
    for f in photo_files[:3]:
        src_hash_before[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()

    arch_result = arch_svc.archive(to_archive, archive_root)
    assert len(arch_result.succeeded) == 10

    # 归档后重新计算同一批源文件哈希，断言与归档前一致
    for f in photo_files[:3]:
        after = hashlib.sha256(f.read_bytes()).hexdigest()
        assert after == src_hash_before[f.name], f"{f.name} 被修改!"
    for item in arch_result.succeeded[:3]:
        assert item.destination.exists()

    # ---- 7. Excel 导出 ----
    all_reopened = tuple(db2.list_photos())
    wb = build_workbook(all_reopened)
    save_workbook_exclusive(wb, export_path)
    wb2 = openpyxl.load_workbook(export_path)
    s = wb2.active
    assert s.title == "施工照片台账"
    assert s.freeze_panes == "A2"
    assert s.auto_filter.ref == "A1:L1"
    assert s.max_row == 21
    dates = [s.cell(r, 2).value for r in range(2, 22)]
    assert dates == sorted(dates), "未按日期排序"

    db2.close()
