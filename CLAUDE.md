# 光伏施工照片台账

## 产品范围

这是仅支持 Windows 的本地桌面应用。V1 只实现：批量导入 JPEG/JPG/PNG、编辑照片台账、筛选、复制归档、规范重命名和导出 Excel。

开始修改前完整阅读：

- docs/superpowers/specs/2026-07-19-pv-photo-ledger-design.md
- docs/superpowers/plans/2026-07-19-pv-photo-ledger-v1.md

严格按实施计划当前任务执行，不提前实现后续功能。

## 固定技术栈

- Python 3.12.10，版本约束 >=3.12,<3.13
- uv 管理 .venv、依赖和 uv.lock
- PySide6 / Qt Widgets
- Python 标准库 sqlite3
- Pillow
- openpyxl
- pytest、pytest-qt、ruff
- PyInstaller onedir

本项目不再使用 Node、React、Tauri、Rust 或 Visual C++ Build Tools。不要恢复旧脚手架。

## 不可违反的文件安全规则

- 原始照片只读。
- 归档只能使用 shutil.copy2，禁止移动、删除或改写原始照片。
- 任何复制不得覆盖已有文件；重名时生成递增序号。
- 测试只能操作 pytest tmp_path 内由测试创建的文件。
- 不访问项目目录外文件，除非用户通过应用文件选择器明确选择。
- 不添加云上传、遥测、登录或业务网络请求。
- 删除台账记录只能删除数据库行和受控缩略图缓存，不得触碰源照片或归档照片。

## 开发规则

- 先写失败测试，确认失败原因，再写最小实现。
- UI 不直接执行 SQL 或文件复制。
- app/domain 只定义领域类型，不依赖 PySide6。
- app/services 不依赖具体窗口控件。
- app/ui 通过服务接口和信号编排业务。
- 后台文件任务使用 Qt 线程池，完成后回到主线程更新 UI。
- 保持文件职责单一，不在 main_window.py 堆积业务逻辑。
- 依赖只安装到项目 .venv，禁止使用系统 pip 安装项目依赖。
- 只修改当前项目，不修改 D:\Aicoding 下其他项目。
- 不执行 git reset --hard、git clean、git push、删除分支或递归删除。
- 不提交 .venv、数据库、缓存、dist、build 或 .claude/settings.local.json。

## Git 工作流

- 稳定分支为 main，开发分支为 codex/v1。
- 功能开发在 codex/v1 完成，不直接修改 main。
- 未经用户明确许可，不添加远程仓库、不推送、不创建 Pull Request。
- pyproject.toml、uv.lock、.python-version 和 packaging/*.spec 必须提交。
- 每次提交前运行 git status --short 和 git diff --cached --name-only。

## 验证命令

- uv run pytest -q
- uv run ruff check .
- uv run python -m compileall -q app
- uv run pyinstaller --noconfirm --clean packaging/pv-photo-ledger.spec

不得声称测试、构建或打包通过，除非实际运行对应命令并看到成功结果。
