# 光伏施工照片台账 Python V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** 使用 Python 3.12 和 PySide6 构建仅支持 Windows 的本地施工照片台账 App，完成批量导入、编辑、复制归档与 Excel 导出。

**Architecture:** PySide6 Qt Widgets 负责桌面界面，独立服务模块负责照片、文件名、归档和 Excel，sqlite3 负责本地持久化。所有耗时文件操作通过 Qt 线程池运行；原始照片只读，任何归档和导出都使用不覆盖的排他目标。

**Tech Stack:** Python 3.12.10、uv、PySide6、sqlite3、Pillow、openpyxl、pytest、pytest-qt、ruff、PyInstaller onedir

## Global Constraints

- 仅支持 Windows 10/11 x64。
- 固定 Python >=3.12,<3.13，使用已安装的 Python 3.12.10，不使用 Python 3.14。
- 使用项目本地 .venv；禁止向系统 Python 安装项目依赖。
- 使用 uv 0.11.19 管理 pyproject.toml、.venv 和 uv.lock。
- V1 仅支持 JPEG、JPG、PNG。
- 原始照片只读；归档只使用 shutil.copy2，禁止 move、rename、unlink、remove 处理源照片。
- 重名目标自动追加递增序号；数据库、归档和 Excel 都不得静默覆盖。
- SQLite 只保存台账、路径和设置，不保存原图二进制。
- 所有业务数据保存在本机，不添加上传、遥测、登录或业务网络请求。
- 所有测试文件只在 pytest tmp_path 中创建和删除。
- .claude/settings.local.json、.venv、数据库、缩略图缓存和打包输出不得提交。
- uv.lock、pyproject.toml、.python-version 和 PyInstaller spec 必须提交。
- 每个任务先写失败测试，再写最小实现；每次提交前检查暂存列表。

---

## File Structure

- pyproject.toml：Python版本、依赖和 pytest/ruff 配置。
- .python-version：固定 3.12。
- app/main.py：QApplication 和主窗口入口。
- app/domain/models.py：枚举、PhotoRecord、PhotoPatch 和批次结果。
- app/db/database.py：SQLite 连接、迁移和 CRUD。
- app/services/photo_metadata.py：扩展名白名单、Pillow 验证、尺寸和 EXIF。
- app/services/thumbnail_cache.py：缩略图缓存。
- app/services/import_service.py：批量导入编排。
- app/services/file_naming.py：Windows 合法路径和唯一名称。
- app/services/archive_service.py：只复制归档。
- app/services/excel_export.py：openpyxl 台账导出。
- app/ui/main_window.py：主布局与模块组合。
- app/ui/widgets/：导入、筛选、照片网格、表格和编辑器。
- app/ui/workers.py：QRunnable、信号和线程池适配。
- tests/：按 app 模块镜像组织测试。
- packaging/pv-photo-ledger.spec：PyInstaller onedir 配置。
- docs/USER_GUIDE.md：用户操作和数据安全说明。
- docs/ACCEPTANCE.md：Windows 验收记录。

---

### Task 1: 建立 Python 3.12、PySide6 和测试空壳

**Files:**
- Create: .python-version
- Create: pyproject.toml
- Create: uv.lock
- Create: app/__init__.py
- Create: app/main.py
- Create: app/ui/__init__.py
- Create: app/ui/main_window.py
- Create: tests/test_main_window.py
- Modify: .gitignore

**Interfaces:**
- Consumes: Python 3.12.10 与 uv 0.11.19。
- Produces: uv run pytest、uv run ruff check .、uv run python -m app.main 可运行的空壳应用。

- [ ] **Step 1: 写 Python 项目配置**

.python-version：

~~~text
3.12
~~~

pyproject.toml：

~~~toml
[project]
name = "pv-photo-ledger"
version = "0.1.0"
description = "Windows photovoltaic construction photo ledger"
requires-python = ">=3.12,<3.13"
dependencies = [
  "openpyxl>=3.1,<4",
  "pillow>=11,<13",
  "pyside6>=6.11,<6.12",
]

[dependency-groups]
dev = [
  "pyinstaller>=6.21,<7",
  "pytest>=8,<10",
  "pytest-qt>=4.5,<5",
  "ruff>=0.12,<1",
]

[tool.uv]
package = false

[tool.pytest.ini_options]
qt_api = "pyside6"
testpaths = ["tests"]
addopts = "-ra"

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM"]
~~~

创建环境：

~~~powershell
uv venv --python "C:\Users\luo_w\AppData\Local\Programs\Python\Python312\python.exe"
uv sync
~~~

Expected: .venv 创建，uv.lock 生成，uv run python --version 输出 Python 3.12.10。

- [ ] **Step 2: 写失败的主窗口测试**

tests/test_main_window.py：

~~~python
from app.ui.main_window import MainWindow


def test_main_window_shows_title_and_import_button(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.windowTitle() == "光伏施工照片台账"
    assert window.import_button.text() == "导入照片"
~~~

执行：

~~~powershell
uv run pytest tests/test_main_window.py -q
~~~

Expected: FAIL，MainWindow 尚不存在。

- [ ] **Step 3: 实现最小窗口**

app/ui/main_window.py：

~~~python
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("光伏施工照片台账")
        self.resize(1280, 800)

        self.import_button = QPushButton("导入照片")
        empty_label = QLabel("选择施工照片开始整理。")

        layout = QVBoxLayout()
        layout.addWidget(self.import_button)
        layout.addWidget(empty_label)
        layout.addStretch()

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)
~~~

app/main.py：

~~~python
import sys

from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def main() -> int:
    application = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
~~~

- [ ] **Step 4: 验证空壳**

~~~powershell
uv run pytest -q
uv run ruff check .
uv run python -m compileall -q app
~~~

Expected: 测试通过，ruff 无错误，compileall 退出码 0。手工运行 uv run python -m app.main，确认窗口出现后由用户正常关闭。

- [ ] **Step 5: 提交空壳**

~~~powershell
git add -- .python-version pyproject.toml uv.lock .gitignore app tests
git diff --cached --name-only
git commit -m "chore: scaffold Python photo ledger app"
~~~

Expected: 暂存列表不含 .venv、.claude/settings.local.json 或任何数据库。

---

### Task 2: 建立领域模型、应用路径和 SQLite 持久化

**Files:**
- Create: app/domain/__init__.py
- Create: app/domain/models.py
- Create: app/db/__init__.py
- Create: app/db/database.py
- Create: app/platform_paths.py
- Create: tests/domain/test_models.py
- Create: tests/db/test_database.py
- Modify: app/main.py

**Interfaces:**
- Consumes: pathlib.Path 和 QStandardPaths。
- Produces: PhotoRecord、PhotoPatch、Database.open、insert_photo、list_photos、update_photo、batch_update、delete_photo。

- [ ] **Step 1: 写模型与数据库失败测试**

models 测试确认 PhotoPatch 未设置字段为 None；数据库测试确认首次建表、source_path 唯一、重开恢复和批量更新不覆盖 description。

~~~python
def test_batch_update_preserves_unset_description(tmp_path, sample_photo):
    database = Database.open(tmp_path / "ledger.db")
    database.insert_photo(sample_photo)

    database.batch_update(
        [sample_photo.id],
        PhotoPatch(project_name="毛坝子光伏项目", process="支架安装"),
    )

    saved = database.list_photos()[0]
    assert saved.project_name == "毛坝子光伏项目"
    assert saved.process == "支架安装"
    assert saved.description == "现场原始说明"
~~~

执行：

~~~powershell
uv run pytest tests/domain tests/db -q
~~~

Expected: FAIL，模型和数据库尚不存在。

- [ ] **Step 2: 实现领域类型**

app/domain/models.py 定义：

~~~python
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class CapturedAtSource(StrEnum):
    EXIF = "exif"
    FILE_MODIFIED = "fileModified"


class ArchiveStatus(StrEnum):
    PENDING = "pending"
    ARCHIVED = "archived"
    MISSING = "missing"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class PhotoRecord:
    id: str
    sequence: int
    captured_at: str
    captured_at_source: CapturedAtSource
    project_name: str
    area: str
    array_name: str
    process: str
    contractor: str
    description: str
    original_file_name: str
    file_size: int
    width: int
    height: int
    source_path: Path
    thumbnail_cache_path: Path
    new_file_name: str = ""
    archived_path: Path | None = None
    notes: str = ""
    archive_status: ArchiveStatus = ArchiveStatus.PENDING
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class PhotoPatch:
    captured_at: str | None = None
    project_name: str | None = None
    area: str | None = None
    array_name: str | None = None
    process: str | None = None
    contractor: str | None = None
    description: str | None = None
    notes: str | None = None
~~~

另定义 ImportFailure、ImportResult、ArchiveItemResult 和 ArchiveBatchResult，批次结果使用不可变 tuple，失败项包含 path 与 reason。

- [ ] **Step 3: 实现数据库和应用路径**

platform_paths.py 使用 QStandardPaths.writableLocation(AppDataLocation/CacheLocation)，为空时抛出明确 RuntimeError。Database.open 接收显式 Path，创建父目录后连接 SQLite，设置 row_factory、foreign_keys、busy_timeout 和 WAL。

photos 表包含设计规格中的全部字段；source_path 使用 COLLATE NOCASE UNIQUE。所有写操作使用 with connection 事务和参数化 SQL。batch_update 只拼接 PhotoPatch 中非 None 的允许字段；字段为空字符串表示用户明确清空。

delete_photo 返回被删除记录的 thumbnail_cache_path，数据库层不删除任何文件。

- [ ] **Step 4: 验证持久化**

~~~powershell
uv run pytest tests/domain tests/db -q
uv run ruff check app/domain app/db app/platform_paths.py tests/domain tests/db
~~~

Expected: 全部通过。

- [ ] **Step 5: 提交领域和数据库**

~~~powershell
git add -- app/domain app/db app/platform_paths.py app/main.py tests/domain tests/db
git diff --cached --name-only
git commit -m "feat: add persistent photo ledger model"
~~~

---

### Task 3: 实现元数据、缩略图和批量导入

**Files:**
- Create: app/services/__init__.py
- Create: app/services/photo_metadata.py
- Create: app/services/thumbnail_cache.py
- Create: app/services/import_service.py
- Create: tests/services/test_photo_metadata.py
- Create: tests/services/test_thumbnail_cache.py
- Create: tests/services/test_import_service.py
- Create: app/ui/widgets/import_button.py
- Create: tests/ui/test_import_button.py
- Modify: app/ui/main_window.py

**Interfaces:**
- Consumes: 用户在 QFileDialog 选择的 Path 列表、Database、ThumbnailCache。
- Produces: read_photo_metadata(path)、ThumbnailCache.create/read/delete、ImportService.import_paths(paths)、ImportResult。

- [ ] **Step 1: 写元数据和导入失败测试**

覆盖：

- .jpg、.JPEG、.png 允许，.txt 拒绝。
- 读取 file_size、width、height。
- 有 DateTimeOriginal 使用 EXIF；无 EXIF 使用 st_mtime。
- 损坏图片失败且不创建记录。
- 同一 resolve 后路径第二次导入进入 skipped。
- 数据库写入失败时删除本次缩略图但保留源图。

~~~python
def test_rejects_unsupported_extension(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("not an image", encoding="utf-8")

    with pytest.raises(UnsupportedImageError, match="不支持"):
        read_photo_metadata(path)
~~~

执行：

~~~powershell
uv run pytest tests/services -q
~~~

Expected: FAIL，服务尚不存在。

- [ ] **Step 2: 实现照片读取和缩略图**

photo_metadata.py 先检查 path.is_file 和扩展名白名单，再用 Image.open(path) 和 image.verify 验证。重新打开图片读取尺寸与 getexif；DateTimeOriginal 标签按 %Y:%m:%d %H:%M:%S 转成 timezone-naive ISO 字符串。失败时使用 datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")。

ThumbnailCache.create 使用 ImageOps.exif_transpose，thumbnail((320, 320))，convert("RGB")，以 JPEG quality=75 保存到 cache_root / f"{photo_id}.jpg"。只删除传入且 resolve 后位于 cache_root 内的缓存文件。

- [ ] **Step 3: 实现导入事务边界**

ImportService 逐项处理并继续非致命失败。顺序为：规范化路径 → 读取元数据 → 生成 ID → 创建缩略图 → 写数据库。数据库写入失败时仅清理刚创建的缩略图。source_path 唯一冲突返回“已导入，已跳过”。

- [ ] **Step 4: 实现导入按钮**

ImportButton 调用 QFileDialog.getOpenFileNames，过滤器为：

~~~python
"施工照片 (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)"
~~~

选择为空时不调用服务。完成后发出 imported(tuple[PhotoRecord, ...]) 信号，并显示成功、跳过、失败数量。实际批量服务调用通过 Task 4 的 WorkerRunner 接入；本任务可用同步假服务验证 UI 契约。

- [ ] **Step 5: 验证并提交**

~~~powershell
uv run pytest tests/services tests/ui/test_import_button.py -q
uv run ruff check app/services app/ui/widgets tests/services tests/ui
git add -- app/services app/ui tests/services tests/ui app/ui/main_window.py
git diff --cached --name-only
git commit -m "feat: import photos with metadata and thumbnails"
~~~

---

### Task 4: 照片网格、列表、筛选、编辑与后台任务

**Files:**
- Create: app/ui/workers.py
- Create: app/ui/ledger_controller.py
- Create: app/ui/widgets/photo_grid.py
- Create: app/ui/widgets/ledger_table.py
- Create: app/ui/widgets/ledger_filters.py
- Create: app/ui/widgets/photo_editor.py
- Create: app/ui/widgets/batch_editor.py
- Create: tests/ui/test_workers.py
- Create: tests/ui/test_filters.py
- Create: tests/ui/test_batch_editor.py
- Create: tests/ui/test_delete_record.py
- Modify: app/ui/main_window.py

**Interfaces:**
- Consumes: Database、PhotoRecord、PhotoPatch 和导入结果。
- Produces: filtered_photos、selected_ids、grid/table 视图、保存/删除反馈、WorkerRunner.run(callable)。

- [ ] **Step 1: 写筛选和编辑失败测试**

三张固定记录验证日期、项目、区域、方阵、工序、状态和关键词组合。关键词只匹配 original_file_name、description、notes。

批量编辑测试断言只发送本次填写的 project_name、process，不包含 description/notes。删除测试断言二次确认文本明确“只删除台账记录，不删除任何照片”，取消不调用删除。

- [ ] **Step 2: 实现纯筛选函数**

~~~python
@dataclass(frozen=True, slots=True)
class LedgerFilters:
    date: str = ""
    project_name: str = ""
    area: str = ""
    array_name: str = ""
    process: str = ""
    archive_status: str = ""
    keyword: str = ""


def filter_photos(
    photos: tuple[PhotoRecord, ...],
    filters: LedgerFilters,
) -> tuple[PhotoRecord, ...]:
    keyword = filters.keyword.strip().casefold()
    return tuple(
        photo
        for photo in photos
        if (not filters.date or photo.captured_at[:10] == filters.date)
        and (not filters.project_name or photo.project_name == filters.project_name)
        and (not filters.area or photo.area == filters.area)
        and (not filters.array_name or photo.array_name == filters.array_name)
        and (not filters.process or photo.process == filters.process)
        and (not filters.archive_status or photo.archive_status == filters.archive_status)
        and (
            not keyword
            or any(
                keyword in value.casefold()
                for value in (
                    photo.original_file_name,
                    photo.description,
                    photo.notes,
                )
            )
        )
    )
~~~

- [ ] **Step 3: 实现线程池适配**

WorkerRunner 使用 QThreadPool.globalInstance；QRunnable 捕获结果和异常并通过 QObject Signal 返回主线程。UI 开始任务时禁用相关按钮并显示进度，finished/error 后恢复。任何异常必须转为用户可见中文消息，不在 UI 线程抛出。

- [ ] **Step 4: 实现网格、列表和编辑**

PhotoGrid 使用 QListView/QStandardItemModel，缩略图读取失败显示占位图。LedgerTable 使用 QTableView 与只读 model，双击选择记录但不直接修改数据库。主窗口按钮切换两种视图，共享筛选与选择。

PhotoEditor 保存单张可编辑字段。BatchEditor 只构造用户勾选字段的 PhotoPatch，并显示“将修改 N 张照片”。N=0 时禁用。

删除记录流程：确认 → database.delete_photo → ThumbnailCache.delete；缓存失败只提示，不回滚数据库；不得读取或删除 source_path/archived_path。

- [ ] **Step 5: 验证并提交**

~~~powershell
uv run pytest tests/ui -q
uv run pytest -q
uv run ruff check .
git add -- app/ui tests/ui
git diff --cached --name-only
git commit -m "feat: add ledger editing and filters"
~~~

---

### Task 5: 实现 Windows 合法命名与只复制归档

**Files:**
- Create: app/services/file_naming.py
- Create: app/services/archive_service.py
- Create: tests/services/test_file_naming.py
- Create: tests/services/test_archive_service.py
- Create: app/ui/widgets/archive_dialog.py
- Create: tests/ui/test_archive_dialog.py
- Modify: app/ui/main_window.py

**Interfaces:**
- Consumes: PhotoRecord、archive_root、Database。
- Produces: sanitize_segment、build_relative_path、next_available_path、ArchiveService.archive、ArchiveBatchResult。

- [ ] **Step 1: 写安全测试**

覆盖非法字符 <>:"/\|?*、控制字符、CON/PRN/AUX/NUL/COM1/LPT1、末尾空格/句点、空字段、中文、超长字段和重名。

归档集成测试使用 tmp_path，断言源字节不变、目标相同、第二次生成 _02、源缺失只失败该项、目标无权限或 ENOSPC 停止批次并标记剩余未执行。

- [ ] **Step 2: 实现命名规则**

~~~python
def sanitize_segment(value: str, fallback: str, max_length: int = 60) -> str:
    cleaned = INVALID_WINDOWS_CHARS.sub("-", value.strip())
    cleaned = CONTROL_CHARS.sub("-", cleaned)
    cleaned = MULTIPLE_DASHES.sub("-", cleaned).rstrip(" .")
    cleaned = cleaned or fallback
    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"{cleaned}-文件"
    return cleaned[:max_length].rstrip(" .") or fallback
~~~

目录为 项目\YYYY-MM-DD\区域-方阵-工序，文件为 YYYY-MM-DD_区域_方阵_工序_0001.ext。next_available_path 从原候选开始，存在时依次尝试 _02、_03。

- [ ] **Step 3: 实现归档服务**

归档前 archive_root.resolve().is_dir。每张调用 shutil.copy2(source, destination)，之后比较 destination.stat().st_size 与 source.stat().st_size，再更新数据库。

代码中不得出现 shutil.move、Path.rename、Path.unlink、os.remove。FileNotFoundError 属于单项失败；PermissionError 和 OSError errno.ENOSPC 属于批次致命失败，停止后续项。

- [ ] **Step 4: 实现确认 UI 并验证**

对话框显示归档数量、根目录、目录示例和“只复制，不删除原图”。无选中照片时不打开。服务通过 WorkerRunner 执行。

~~~powershell
uv run pytest tests/services/test_file_naming.py tests/services/test_archive_service.py tests/ui/test_archive_dialog.py -q
uv run ruff check .
~~~

- [ ] **Step 5: 提交归档**

~~~powershell
git add -- app/services/file_naming.py app/services/archive_service.py app/ui/widgets/archive_dialog.py tests
git diff --cached --name-only
git commit -m "feat: safely archive copied photos"
~~~

---

### Task 6: 导出 WPS/Excel 施工照片台账

**Files:**
- Create: app/services/excel_export.py
- Create: tests/services/test_excel_export.py
- Create: app/ui/widgets/export_button.py
- Create: tests/ui/test_export_button.py
- Modify: app/ui/main_window.py

**Interfaces:**
- Consumes: 当前筛选的 PhotoRecord 序列、用户选择的 .xlsx 路径。
- Produces: build_workbook(photos) -> Workbook、save_workbook_exclusive(workbook, path)。

- [ ] **Step 1: 写 Excel 失败测试**

使用 openpyxl.load_workbook 重新打开输出，断言：

- 工作表名为 施工照片台账。
- 12 列顺序与设计规格完全一致。
- 按 captured_at、sequence 排序。
- archived_path 优先，否则 source_path。
- freeze_panes == "A2"。
- auto_filter.ref == "A1:L1"。
- 日期显示 YYYY-MM-DD。
- 已存在目标抛出 FileExistsError 且内容不变。

- [ ] **Step 2: 实现工作簿**

~~~python
HEADERS = (
    "序号",
    "拍摄日期",
    "项目名称",
    "施工区域",
    "方阵",
    "施工工序",
    "施工单位",
    "照片说明",
    "原文件名",
    "新文件名",
    "照片路径",
    "备注",
)


def build_workbook(photos: Sequence[PhotoRecord]) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "施工照片台账"
    sheet.append(HEADERS)
    for photo in sorted(photos, key=lambda item: (item.captured_at, item.sequence)):
        sheet.append(photo_to_row(photo))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:L1"
    apply_column_widths(sheet)
    return workbook
~~~

- [ ] **Step 3: 实现排他保存与 UI**

openpyxl 不能直接以 x 模式保存，因此先在同目录创建 NamedTemporaryFile(delete=False)，workbook.save(temp)，再用 os.link(temp, destination) 创建排他目标；若平台不支持 hard link，使用 os.open(destination, O_CREAT|O_EXCL|O_WRONLY) 和 copyfileobj。fallback 复制失败时只删除本次通过 O_EXCL 新建的不完整目标；finally 只删除本次临时文件。任何已存在目标都不删除。

导出按钮无记录时禁用；默认名为 施工照片台账_YYYY-MM-DD.xlsx；保存成功显示完整路径。

- [ ] **Step 4: 验证并提交**

~~~powershell
uv run pytest tests/services/test_excel_export.py tests/ui/test_export_button.py -q
uv run pytest -q
uv run ruff check .
git add -- app/services/excel_export.py app/ui/widgets/export_button.py tests app/ui/main_window.py
git diff --cached --name-only
git commit -m "feat: export construction photo ledger to Excel"
~~~

---

### Task 7: PyInstaller onedir 打包与 Windows 验收

**Files:**
- Create: packaging/pv-photo-ledger.spec
- Create: docs/USER_GUIDE.md
- Create: docs/ACCEPTANCE.md
- Create: tests/fixtures/README.md
- Modify: pyproject.toml

**Interfaces:**
- Consumes: Tasks 1-6 完整应用。
- Produces: dist/光伏施工照片台账/ 可运行目录和验收记录。

- [ ] **Step 1: 创建 onedir spec**

packaging/pv-photo-ledger.spec 使用 Analysis(["app/main.py"])、collect_data_files("PySide6")、COLLECT；EXE 名为 光伏施工照片台账，console=False。不得使用 onefile。spec 中项目根目录通过 Path(SPECPATH).resolve().parent 计算（SPECPATH 是 packaging 目录本身，不是 spec 文件路径），不写用户绝对路径。

- [ ] **Step 2: 运行全量自动验证**

~~~powershell
uv run pytest -q
uv run ruff check .
uv run python -m compileall -q app
uv run pyinstaller --noconfirm --clean packaging/pv-photo-ledger.spec
~~~

Expected: 所有命令退出码 0；dist\光伏施工照片台账\光伏施工照片台账.exe 存在。

- [ ] **Step 3: 手工验收并记录**

docs/ACCEPTANCE.md 记录日期、Windows版本、测试数据数量、结果和证据路径：

- 导入至少 100 张实际或脱敏照片。
- 验证 EXIF 与文件时间回退。
- 批量编辑、单张说明、重启恢复和组合筛选。
- 移走源文件后显示 missing。
- 两次归档无覆盖，源图哈希不变。
- WPS 与 Excel 打开输出。
- 没有安装 Python 的测试机运行 onedir 包。

未执行项必须标为“未执行”，失败项记录真实错误与复现步骤。

- [ ] **Step 4: 编写用户指南**

说明安装/解压、启动、导入、编辑、筛选、归档、导出、数据位置、备份和常见错误。明确应用不会删除原图、不会云备份，卸载应用不会删除用户归档照片。

- [ ] **Step 5: 提交打包与文档**

~~~powershell
git add -- packaging/pv-photo-ledger.spec docs/USER_GUIDE.md docs/ACCEPTANCE.md tests/fixtures/README.md pyproject.toml
git diff --cached --name-only
git commit -m "build: add Windows onedir packaging"
~~~

---

## Final Verification Gate

在声称 V1 完成前，从 D:\Aicoding\pv-photo-ledger 重新运行：

~~~powershell
uv run pytest -q
uv run ruff check .
uv run python -m compileall -q app
uv run pyinstaller --noconfirm --clean packaging/pv-photo-ledger.spec
git status --short
~~~

必须报告每条命令的真实结果、打包目录完整路径和未解决项。不得清理项目外文件，不得因打包成功而忽略测试失败，不得提交 .venv、数据库、缓存、dist 或 .claude/settings.local.json。
