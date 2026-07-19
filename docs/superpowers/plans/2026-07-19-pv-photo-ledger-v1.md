# 光伏施工照片台账 V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** 构建一款仅支持 Windows 的本地桌面应用，批量导入施工照片、编辑台账、复制归档并导出 Excel。

**Architecture:** React/TypeScript 负责照片网格、批量编辑、筛选和 Excel 工作簿生成；Tauri 2/Rust 负责系统文件对话框之外的本地文件验证、EXIF、缩略图、SQLite 和安全复制。前后端仅通过显式 Tauri commands 交换 camelCase DTO，原始照片永不被移动、改写或删除。

**Tech Stack:** Tauri 2、React 19、TypeScript、Vite、Rust stable-msvc、rusqlite bundled、image、kamadak-exif、SheetJS、Vitest、Testing Library

## Global Constraints

- 仅支持 Windows 10/11 x64，应用标识固定为 com.pvphotoledger.app。
- 使用 Tauri 2；Rust 必须使用 stable-msvc 工具链。
- 当前电脑 Node.js 26.3.0、npm 11.16.0 和 WebView2 150.0.4078.83 已可用；PowerShell 中统一调用 npm.cmd，禁止修改系统执行策略。
- Rust/Cargo 当前未安装；执行 Task 1 前须获得用户对安装 Rust 和必要 Microsoft C++ Build Tools 的明确许可。
- 首版仅支持 JPEG、JPG、PNG。
- 原始照片只读；归档只复制，不移动、不删除、不改写。
- 文件重名自动追加递增序号，禁止静默覆盖。
- SQLite 只保存台账、路径和设置，不保存原图二进制。
- 所有业务数据保存在本机，不发起业务网络请求。
- .claude/settings.local.json 不提交，不包含账号、密码、Token 或密钥。
- 每个任务只暂存其 Files 列出的文件；提交前必须检查 git diff --cached --name-only，避免带入 D:\Aicoding 中其他项目的改动。

---

## File Structure

- CLAUDE.md：Claude Code 的产品边界、开发规则和验证命令。
- .claude/settings.local.json：本机 Claude Code 最小权限。
- .gitignore：忽略本机设置、依赖、构建产物、数据库和缩略图缓存。
- package.json：前端依赖与 npm 脚本。
- src/domain/photo.ts：前端领域类型和 Tauri command 接口。
- src/lib/tauri.ts：invoke 封装；组件不直接调用 invoke。
- src/features/import/：导入按钮、结果提示和导入状态。
- src/features/ledger/：照片网格、列表、选择、编辑和筛选。
- src/features/archive/：归档确认、进度和结果。
- src/features/export/：Excel 字段映射、排序和工作簿生成。
- src/App.tsx：只负责页面布局与模块组合。
- src-tauri/src/domain.rs：Rust DTO 和数据库行映射。
- src-tauri/src/database.rs：连接、迁移和台账 CRUD。
- src-tauri/src/file_metadata.rs：格式验证、EXIF、文件大小和图片尺寸。
- src-tauri/src/thumbnail_cache.rs：在 Windows 应用缓存目录生成、读取和删除缩略图；不改写源照片。
- src-tauri/src/file_naming.rs：Windows 合法路径段和唯一文件名。
- src-tauri/src/archive_service.rs：安全复制和逐项结果。
- src-tauri/src/commands.rs：薄 Tauri command 层。
- src-tauri/src/lib.rs：应用初始化和命令注册。
- src-tauri/migrations/001_initial.sql：首版数据库结构。
- tests/：前端单元与组件测试。
- src-tauri/src/*_tests.rs：Rust 单元测试与临时目录集成测试。

---

### Task 1: 建立可运行的 Tauri 项目与 Claude Code 规则

**Files:**
- Create: CLAUDE.md
- Create: .claude/settings.local.json
- Create: .gitignore
- Create: package.json
- Create: index.html
- Create: tsconfig.json
- Create: vite.config.ts
- Create: src/main.tsx
- Create: src/App.tsx
- Create: src/styles.css
- Create: src/App.test.tsx
- Create: src-tauri/Cargo.toml
- Create: src-tauri/build.rs
- Create: src-tauri/tauri.conf.json
- Create: src-tauri/capabilities/default.json
- Create: src-tauri/src/main.rs
- Create: src-tauri/src/lib.rs

**Interfaces:**
- Consumes: Windows、WebView2、Node.js 26.3.0、npm.cmd 11.16.0；用户批准后安装的 Rust stable-msvc。
- Produces: npm.cmd run test、npm.cmd run build、npm.cmd run tauri dev 和 cargo test 可运行的空壳应用。

- [ ] **Step 1: 安装并验证 Windows 编译前置**

先请求用户批准安装；得到批准后执行：

~~~powershell
winget install --id Rustlang.Rustup --source winget
rustup default stable-msvc
rustc --version
cargo --version
~~~

Expected: rustc 和 cargo 均输出版本；默认 host 以 pc-windows-msvc 结尾。若 Tauri 构建报告缺少 link.exe，再通过 Visual Studio Installer 安装 Desktop development with C++，不要静默安装额外工作负载。

- [ ] **Step 2: 写入项目规则和最小权限**

CLAUDE.md 使用以下完整内容：

~~~markdown
# 光伏施工照片台账

## 产品范围

这是仅支持 Windows 的本地桌面应用。V1 只实现：批量导入 JPEG/JPG/PNG、编辑照片台账、筛选、复制归档、规范重命名和导出 Excel。

## 技术栈

Tauri 2、React、TypeScript、Vite、Rust stable-msvc、SQLite、SheetJS、Vitest。

## 不可违反的文件安全规则

- 原始照片只读。
- 归档只能复制，禁止移动、删除或改写原始照片。
- 任何复制不得覆盖已有文件；重名时生成递增序号。
- 测试只能操作系统临时目录内由测试创建的文件。
- 不访问项目目录外文件，除非用户通过应用文件选择器明确选择。
- 不添加云上传、遥测、登录或业务网络请求。

## 开发规则

- 先写失败测试，再写最小实现。
- React 组件不直接调用 Tauri invoke，统一经 src/lib/tauri.ts。
- Rust command 只做参数转换和调用服务；文件与数据库逻辑放在独立模块。
- DTO 在 Rust 使用 serde rename_all = camelCase，与 TypeScript 字段完全一致。
- 保持文件职责单一，不在 App.tsx 堆积业务逻辑。
- 不修改 D:\Aicoding 下其他项目。
- 不执行 git reset --hard、git clean、git push、删除分支或递归删除。

## 验证命令

- npm.cmd run test
- npm.cmd run build
- cargo test --manifest-path src-tauri/Cargo.toml
- npm.cmd run tauri build
~~~

.claude/settings.local.json 使用以下内容：

~~~json
{
  "permissions": {
    "defaultMode": "default",
    "allow": [
      "Read",
      "Glob",
      "Grep",
      "Edit",
      "Write",
      "Bash(npm.cmd run test:*)",
      "Bash(npm.cmd run build:*)",
      "Bash(npm.cmd run tauri:*)",
      "Bash(cargo test:*)",
      "Bash(cargo check:*)",
      "Bash(git status:*)",
      "Bash(git diff:*)",
      "Bash(git log:*)"
    ],
    "deny": [
      "Bash(git push:*)",
      "Bash(git reset:*)",
      "Bash(git clean:*)",
      "Bash(git branch -D:*)",
      "Bash(rm:*)",
      "Bash(del:*)",
      "Bash(Remove-Item:*)"
    ]
  }
}
~~~

.gitignore 至少包含：

~~~gitignore
node_modules/
dist/
src-tauri/target/
.claude/settings.local.json
*.db
*.db-shm
*.db-wal
thumbnail-cache/
.DS_Store
~~~

验证 JSON：

~~~powershell
Get-Content -Raw .claude\settings.local.json | ConvertFrom-Json | Out-Null
git check-ignore .claude/settings.local.json
~~~

Expected: JSON 无错误，git check-ignore 输出 .claude/settings.local.json。

- [ ] **Step 3: 写失败的应用外壳测试**

src/App.test.tsx：

~~~tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App", () => {
  it("shows the product title and import action", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "光伏施工照片台账" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "导入照片" })).toBeInTheDocument();
  });
});
~~~

执行：

~~~powershell
npm.cmd run test -- --run
~~~

Expected: FAIL，因为 package.json 和 App 尚未完成。

- [ ] **Step 4: 创建最小可运行外壳**

package.json：

~~~json
{
  "name": "pv-photo-ledger",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "test": "vitest",
    "tauri": "tauri"
  },
  "dependencies": {
    "@tauri-apps/api": "^2.0.0",
    "@tauri-apps/plugin-dialog": "^2.0.0",
    "react": "^19.0.0",
    "react-dom": "^19.0.0",
    "xlsx": "^0.18.5"
  },
  "devDependencies": {
    "@tauri-apps/cli": "^2.0.0",
    "@testing-library/jest-dom": "^6.0.0",
    "@testing-library/react": "^16.0.0",
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@vitejs/plugin-react": "^4.0.0",
    "jsdom": "^26.0.0",
    "typescript": "^5.0.0",
    "vite": "^7.0.0",
    "vitest": "^3.0.0"
  }
}
~~~

src/App.tsx：

~~~tsx
export default function App() {
  return (
    <main className="app-shell">
      <header>
        <h1>光伏施工照片台账</h1>
        <button type="button">导入照片</button>
      </header>
      <section aria-label="照片台账">
        <p>选择施工照片开始整理。</p>
      </section>
    </main>
  );
}
~~~

src/main.tsx：

~~~tsx
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode><App /></React.StrictMode>,
);
~~~

src-tauri/src/main.rs：

~~~rust
fn main() {
    pv_photo_ledger_lib::run();
}
~~~

src-tauri/src/lib.rs：

~~~rust
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .run(tauri::generate_context!())
        .expect("failed to run pv photo ledger");
}
~~~

src-tauri/Cargo.toml 的运行依赖固定包含：

~~~toml
[package]
name = "pv-photo-ledger"
version = "0.1.0"
description = "Windows photovoltaic construction photo ledger"
edition = "2021"

[lib]
name = "pv_photo_ledger_lib"
crate-type = ["staticlib", "cdylib", "rlib"]

[build-dependencies]
tauri-build = { version = "2", features = [] }

[dependencies]
tauri = { version = "2", features = [] }
tauri-plugin-dialog = "2"
serde = { version = "1", features = ["derive"] }
serde_json = "1"
rusqlite = { version = "0.40", features = ["bundled"] }
chrono = { version = "0.4", features = ["serde"] }
uuid = { version = "1", features = ["v4", "serde"] }
image = "0.25"
kamadak-exif = "0.6"
base64 = "0.22"
thiserror = "2"
~~~

安装和验证：

~~~powershell
npm.cmd install
npm.cmd run test -- --run
npm.cmd run build
cargo check --manifest-path src-tauri/Cargo.toml
~~~

Expected: 全部退出码 0；测试 1 passed；dist 生成；Cargo check 完成。

- [ ] **Step 5: 提交项目外壳**

~~~powershell
git add -- pv-photo-ledger/CLAUDE.md pv-photo-ledger/.gitignore pv-photo-ledger/package.json pv-photo-ledger/package-lock.json pv-photo-ledger/index.html pv-photo-ledger/tsconfig.json pv-photo-ledger/vite.config.ts pv-photo-ledger/src pv-photo-ledger/src-tauri
git diff --cached --name-only
git commit -m "chore: scaffold PV photo ledger desktop app"
~~~

Expected: 暂存列表不包含 .claude/settings.local.json，也不包含 pv-photo-ledger 以外路径。

---

### Task 2: 建立照片领域模型与 SQLite 持久化

**Files:**
- Create: src/domain/photo.ts
- Create: src/lib/tauri.ts
- Create: src-tauri/migrations/001_initial.sql
- Create: src-tauri/src/domain.rs
- Create: src-tauri/src/database.rs
- Create: src-tauri/src/database_tests.rs
- Modify: src-tauri/src/lib.rs

**Interfaces:**
- Consumes: Tauri AppHandle 和 Windows app_data_dir。
- Produces: PhotoRecord、PhotoPatch、list_photos()、update_photo(id, patch)、batch_update(ids, patch)、delete_photo(id)；Rust Database::open、insert_photo、list_photos、update_photo、batch_update、delete_photo。

- [ ] **Step 1: 写数据库失败测试**

src-tauri/src/database_tests.rs 定义三个测试：首次迁移后 photos 表存在；插入后重开数据库仍可读取；batch_update 只修改 patch 中 Some 的字段。测试数据库必须位于 tempfile::tempdir()，Cargo.toml 增加 dev-dependency tempfile = "3"。

核心断言：

~~~rust
#[test]
fn batch_update_preserves_unset_description() {
    let dir = tempfile::tempdir().unwrap();
    let db = Database::open(dir.path().join("ledger.db")).unwrap();
    let photo = sample_photo("a.jpg", "现场原始说明");
    db.insert_photo(&photo).unwrap();

    db.batch_update(
        &[photo.id.clone()],
        &PhotoPatch {
            project_name: Some("毛坝子光伏项目".into()),
            description: None,
            ..PhotoPatch::default()
        },
    ).unwrap();

    let saved = db.list_photos().unwrap().remove(0);
    assert_eq!(saved.project_name, "毛坝子光伏项目");
    assert_eq!(saved.description, "现场原始说明");
}
~~~

执行：

~~~powershell
cargo test --manifest-path src-tauri/Cargo.toml database_tests
~~~

Expected: FAIL，因为 Database、PhotoRecord 和 PhotoPatch 尚不存在。

- [ ] **Step 2: 实现迁移和领域类型**

001_initial.sql 明确定义 photos 表、source_path 唯一约束及常用筛选索引：

~~~sql
CREATE TABLE IF NOT EXISTS photos (
  id TEXT PRIMARY KEY,
  sequence INTEGER NOT NULL,
  captured_at TEXT NOT NULL,
  captured_at_source TEXT NOT NULL CHECK(captured_at_source IN ('exif', 'fileModified')),
  project_name TEXT NOT NULL DEFAULT '',
  area TEXT NOT NULL DEFAULT '',
  array_name TEXT NOT NULL DEFAULT '',
  process TEXT NOT NULL DEFAULT '',
  contractor TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  original_file_name TEXT NOT NULL,
  file_size INTEGER NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  thumbnail_cache_path TEXT NOT NULL,
  new_file_name TEXT NOT NULL DEFAULT '',
  source_path TEXT NOT NULL UNIQUE,
  archived_path TEXT,
  notes TEXT NOT NULL DEFAULT '',
  archive_status TEXT NOT NULL DEFAULT 'pending' CHECK(archive_status IN ('pending', 'archived', 'missing', 'failed')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_captured_at ON photos(captured_at);
CREATE INDEX IF NOT EXISTS idx_photos_filters ON photos(project_name, area, array_name, process);
~~~

domain.rs 中所有前端 DTO 使用：

~~~rust
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PhotoRecord {
    pub id: String,
    pub sequence: i64,
    pub captured_at: String,
    pub captured_at_source: CapturedAtSource,
    pub project_name: String,
    pub area: String,
    pub array_name: String,
    pub process: String,
    pub contractor: String,
    pub description: String,
    pub original_file_name: String,
    pub file_size: i64,
    pub width: u32,
    pub height: u32,
    pub thumbnail_data_url: Option<String>,
    pub new_file_name: String,
    pub source_path: String,
    pub archived_path: Option<String>,
    pub notes: String,
    pub archive_status: ArchiveStatus,
    pub created_at: String,
    pub updated_at: String,
}

#[derive(Debug, Clone, Default, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PhotoPatch {
    pub captured_at: Option<String>,
    pub project_name: Option<String>,
    pub area: Option<String>,
    pub array_name: Option<String>,
    pub process: Option<String>,
    pub contractor: Option<String>,
    pub description: Option<String>,
    pub notes: Option<String>,
}
~~~

domain.rs 另定义不序列化给前端的 StoredPhotoRecord，它包含与 PhotoRecord 相同的持久化字段并以 thumbnail_cache_path: String 取代 thumbnail_data_url。Database 的 insert/list/update/batch_update 使用 StoredPhotoRecord；commands.rs 读取缓存后通过 PhotoRecord::from_stored(stored, thumbnail_data_url) 转成前端 DTO，避免数据库层依赖缩略图编码。

src/domain/photo.ts 必须与 Rust 序列化字段一致：

~~~ts
export type CapturedAtSource = "exif" | "fileModified";
export type ArchiveStatus = "pending" | "archived" | "missing" | "failed";

export interface PhotoRecord {
  id: string;
  sequence: number;
  capturedAt: string;
  capturedAtSource: CapturedAtSource;
  projectName: string;
  area: string;
  arrayName: string;
  process: string;
  contractor: string;
  description: string;
  originalFileName: string;
  fileSize: number;
  width: number;
  height: number;
  thumbnailDataUrl: string | null;
  newFileName: string;
  sourcePath: string;
  archivedPath: string | null;
  notes: string;
  archiveStatus: ArchiveStatus;
  createdAt: string;
  updatedAt: string;
}

export interface PhotoPatch {
  capturedAt?: string;
  projectName?: string;
  area?: string;
  arrayName?: string;
  process?: string;
  contractor?: string;
  description?: string;
  notes?: string;
}
~~~

database.rs 使用 rusqlite::Connection::open，open 后执行 include_str!("../migrations/001_initial.sql")；写操作使用事务和命名参数；任何错误转换为可显示的 AppError，不使用 unwrap。

- [ ] **Step 3: 暴露薄 command 层并验证**

src/lib/tauri.ts：

~~~ts
import { invoke } from "@tauri-apps/api/core";
import type { PhotoPatch, PhotoRecord } from "../domain/photo";

export const ledgerApi = {
  listPhotos: () => invoke<PhotoRecord[]>("list_photos"),
  updatePhoto: (id: string, patch: PhotoPatch) =>
    invoke<PhotoRecord>("update_photo", { id, patch }),
  batchUpdate: (ids: string[], patch: PhotoPatch) =>
    invoke<PhotoRecord[]>("batch_update", { ids, patch }),
  deletePhoto: (id: string) => invoke<void>("delete_photo", { id }),
};
~~~

lib.rs 在 setup 中分别计算 app.path().app_data_dir() 与 app.path().app_cache_dir()、create_dir_all、打开 ledger.db 并 manage Database 与 ThumbnailCache；invoke_handler 注册 list_photos、update_photo、batch_update、delete_photo。list_photos 在返回前检查 source_path 是否存在：不存在则把状态更新为 missing；存在且不是已归档记录则保持 pending。delete_photo 只删除数据库行和该行的 thumbnail_cache_path，禁止触碰 source_path 与 archived_path。命令函数不包含 SQL。

执行：

~~~powershell
cargo test --manifest-path src-tauri/Cargo.toml
npm.cmd run build
~~~

Expected: Rust 测试全部通过，TypeScript build 通过。

- [ ] **Step 4: 提交持久化基础**

~~~powershell
git add -- pv-photo-ledger/src/domain pv-photo-ledger/src/lib pv-photo-ledger/src-tauri/migrations pv-photo-ledger/src-tauri/src
git diff --cached --name-only
git commit -m "feat: add persistent photo ledger model"
~~~

---

### Task 3: 批量导入照片并读取时间与缩略图

**Files:**
- Create: src/features/import/ImportPhotosButton.tsx
- Create: src/features/import/ImportResultNotice.tsx
- Create: src/features/import/ImportPhotosButton.test.tsx
- Create: src-tauri/src/file_metadata.rs
- Create: src-tauri/src/file_metadata_tests.rs
- Create: src-tauri/src/thumbnail_cache.rs
- Create: src-tauri/src/thumbnail_cache_tests.rs
- Modify: src/domain/photo.ts
- Modify: src/lib/tauri.ts
- Modify: src-tauri/src/commands.rs
- Modify: src-tauri/src/lib.rs
- Modify: src/App.tsx

**Interfaces:**
- Consumes: 用户通过 Tauri dialog 选择的绝对路径数组。
- Produces: ImportResult { imported: PhotoRecord[]; skipped: ImportFailure[] }、importPhotos(paths: string[])，以及 PhotoRecord.thumbnailDataUrl 供网格显示。

- [ ] **Step 1: 写元数据失败测试**

覆盖：扩展名大小写；PNG/JPEG 允许；TXT 拒绝；读取 fileSize、width、height；无 EXIF 时 capturedAtSource 为 fileModified；同一路径第二次导入进入 skipped 且数据库只有一条；重启后能从缓存重新加载缩略图；删除台账记录会删除缩略图缓存但保留源照片和归档照片。

~~~rust
#[test]
fn rejects_unsupported_extension() {
    let result = validate_image_path(Path::new("D:\\photos\\note.txt"));
    assert!(matches!(result, Err(AppError::UnsupportedFormat(_))));
}
~~~

执行：

~~~powershell
cargo test --manifest-path src-tauri/Cargo.toml file_metadata_tests
~~~

Expected: FAIL，函数不存在。

- [ ] **Step 2: 实现安全元数据读取**

file_metadata.rs 必须：

- 先用 Path::extension 做不区分大小写的 jpg、jpeg、png 白名单。
- 用 std::fs::metadata 检查 is_file。
- JPEG 优先从 EXIF DateTimeOriginal 解析 %Y:%m:%d %H:%M:%S。
- 解析失败或 PNG 使用 metadata.modified() 转 RFC3339，并返回 fileModified。
- image::ImageReader::open(...).with_guessed_format().decode() 验证图片及读取 width、height；metadata.len() 读取 fileSize。
- ThumbnailCache 将缩略图限制在 320x240，编码为 JPEG 质量 75，写入 app_cache_dir 下以记录 ID 命名的文件；返回给前端时读取缓存并编码为 data:image/jpeg;base64,...。
- 不写回源文件。

ImportFailure 结构：

~~~rust
#[derive(Debug, Clone, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportFailure {
    pub path: String,
    pub reason: String,
}

#[derive(Debug, Clone, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportResult {
    pub imported: Vec<PhotoRecord>,
    pub skipped: Vec<ImportFailure>,
}
~~~

import_photos 对每个路径独立处理；失败不终止整批；source_path 唯一冲突转为“已导入，已跳过”。数据库写入失败时删除本次新建的缩略图缓存；不得删除源照片。

- [ ] **Step 3: 写并实现导入组件测试**

失败测试模拟 open 返回两个路径，模拟 ledgerApi.importPhotos 返回一条成功一条失败，断言按钮显示“已导入 1 张，跳过 1 张”。

组件使用 @tauri-apps/plugin-dialog：

~~~tsx
const paths = await open({
  multiple: true,
  filters: [{ name: "施工照片", extensions: ["jpg", "jpeg", "png"] }],
});
if (!paths) return;
const result = await ledgerApi.importPhotos(Array.isArray(paths) ? paths : [paths]);
onImported(result.imported);
setResult(result);
~~~

执行：

~~~powershell
npm.cmd run test -- --run
cargo test --manifest-path src-tauri/Cargo.toml
npm.cmd run build
~~~

Expected: 全部通过。

- [ ] **Step 4: 提交导入闭环**

~~~powershell
git add -- pv-photo-ledger/src pv-photo-ledger/src-tauri/src
git diff --cached --name-only
git commit -m "feat: import photos with metadata and thumbnails"
~~~

---

### Task 4: 照片网格、筛选与单张/批量编辑

**Files:**
- Create: src/features/ledger/useLedger.ts
- Create: src/features/ledger/PhotoGrid.tsx
- Create: src/features/ledger/LedgerTable.tsx
- Create: src/features/ledger/PhotoEditor.tsx
- Create: src/features/ledger/BatchEditor.tsx
- Create: src/features/ledger/LedgerFilters.tsx
- Create: src/features/ledger/ledgerSelectors.ts
- Create: src/features/ledger/ledgerSelectors.test.ts
- Create: src/features/ledger/BatchEditor.test.tsx
- Modify: src/App.tsx
- Modify: src/styles.css

**Interfaces:**
- Consumes: PhotoRecord[]、PhotoPatch、ledgerApi.updatePhoto、ledgerApi.batchUpdate。
- Produces: selectedIds: Set<string>、LedgerFilters、filteredPhotos、grid/table 视图状态、保存或删除的成功/错误状态。

- [ ] **Step 1: 写筛选和批量编辑失败测试**

ledgerSelectors.test.ts 使用固定的三张照片验证日期、项目、区域、方阵、工序、归档状态和关键词可组合；关键词只匹配 originalFileName、description、notes。

BatchEditor.test.tsx 选择两张照片，填写 projectName 和 process，提交后断言：

~~~ts
expect(batchUpdate).toHaveBeenCalledWith(
  ["photo-1", "photo-2"],
  { projectName: "毛坝子光伏项目", process: "支架安装" },
);
~~~

且 patch 不含 description 和 notes。再增加删除测试：用户点击删除后先出现“只删除台账记录，不删除任何照片”的确认；确认后只调用 deletePhoto(id)，取消时不调用。

执行：

~~~powershell
npm.cmd run test -- --run
~~~

Expected: FAIL，组件和 selector 不存在。

- [ ] **Step 2: 实现纯筛选函数**

ledgerSelectors.ts 导出：

~~~ts
export interface LedgerFilters {
  date: string;
  projectName: string;
  area: string;
  arrayName: string;
  process: string;
  archiveStatus: "" | "pending" | "archived" | "missing" | "failed";
  keyword: string;
}

export function filterPhotos(
  photos: PhotoRecord[],
  filters: LedgerFilters,
): PhotoRecord[] {
  const keyword = filters.keyword.trim().toLocaleLowerCase("zh-CN");
  return photos.filter((photo) =>
    (!filters.date || photo.capturedAt.slice(0, 10) === filters.date) &&
    (!filters.projectName || photo.projectName === filters.projectName) &&
    (!filters.area || photo.area === filters.area) &&
    (!filters.arrayName || photo.arrayName === filters.arrayName) &&
    (!filters.process || photo.process === filters.process) &&
    (!filters.archiveStatus || photo.archiveStatus === filters.archiveStatus) &&
    (!keyword || [photo.originalFileName, photo.description, photo.notes]
      .some((value) => value.toLocaleLowerCase("zh-CN").includes(keyword)))
  );
}
~~~

- [ ] **Step 3: 实现编辑界面和保存反馈**

useLedger 负责加载、更新、批量更新、删除和 error；PhotoGrid/LedgerTable 只渲染数据并发出选择事件；两种视图通过显式按钮切换且共享筛选与选择状态；PhotoEditor 保存单张全部可编辑字段；BatchEditor 只提交用户本次显式填写的公共字段。PhotoGrid 使用 thumbnailDataUrl，缓存读取失败时显示文件类型占位图，不尝试直接读取任意 file:// 路径。

批量编辑打开时显示“将修改 N 张照片”；N 为 0 时禁用提交。数据库失败时保留表单值并显示错误，不显示成功。删除台账记录必须二次确认，完成后从界面移除记录；Rust 层保证源照片和已归档照片都不删除。

执行：

~~~powershell
npm.cmd run test -- --run
npm.cmd run build
~~~

Expected: 全部通过；App.tsx 只组合顶部工具栏、左侧 LedgerFilters、主视图和右侧编辑面板。

- [ ] **Step 4: 提交台账编辑器**

~~~powershell
git add -- pv-photo-ledger/src
git diff --cached --name-only
git commit -m "feat: add ledger editing and filters"
~~~

---

### Task 5: 安全复制归档与规范重命名

**Files:**
- Create: src/features/archive/ArchiveDialog.tsx
- Create: src/features/archive/ArchiveResult.tsx
- Create: src/features/archive/ArchiveDialog.test.tsx
- Create: src-tauri/src/file_naming.rs
- Create: src-tauri/src/file_naming_tests.rs
- Create: src-tauri/src/archive_service.rs
- Create: src-tauri/src/archive_service_tests.rs
- Modify: src/domain/photo.ts
- Modify: src/lib/tauri.ts
- Modify: src-tauri/src/commands.rs
- Modify: src-tauri/src/lib.rs
- Modify: src/App.tsx

**Interfaces:**
- Consumes: photoIds: string[]、archiveRoot: string。
- Produces: ArchiveBatchResult { succeeded: ArchiveItemResult[]; failed: ArchiveItemResult[] } 和更新后的 PhotoRecord。

- [ ] **Step 1: 写文件名和归档失败测试**

文件名测试覆盖 Windows 非法字符、保留名 CON、尾部空格/句点、空字段、中文、超过 180 字符和重名。

归档集成测试在 tempfile 中创建 source 和 target，断言：

- 源文件仍存在且字节未改变。
- 目标文件存在且字节相同。
- 第二次归档生成 _02，不覆盖第一次文件。
- 源文件缺失只失败该项。
- 目标根目录是文件时返回明确错误。

执行：

~~~powershell
cargo test --manifest-path src-tauri/Cargo.toml file_naming_tests archive_service_tests
~~~

Expected: FAIL，模块不存在。

- [ ] **Step 2: 实现纯文件名规则**

公开接口固定为：

~~~rust
pub fn sanitize_segment(value: &str, fallback: &str) -> String;
pub fn build_archive_relative_path(photo: &PhotoRecord) -> PathBuf;
pub fn next_available_path(candidate: &Path) -> Result<PathBuf, AppError>;
~~~

目录结构：

~~~text
项目名称\YYYY-MM-DD\施工区域-方阵-施工工序\
~~~

文件名：

~~~text
YYYY-MM-DD_施工区域_方阵_施工工序_0001.jpg
~~~

缺失字段分别回退为 未填写项目、未填写区域、未填写方阵、未填写工序。sanitize_segment 将 <>:"/\|?* 和控制字符替换为 -，合并连续短横线，移除末尾空格和句点；Windows 保留名追加 -文件。

- [ ] **Step 3: 实现只复制的归档服务**

archive_service 唯一允许的文件变更是：

~~~rust
std::fs::create_dir_all(parent)?;
let bytes_copied = std::fs::copy(&photo.source_path, &destination)?;
~~~

复制前验证源文件存在、目标根目录是目录；复制后验证 bytes_copied 等于源文件长度，再更新数据库 archived_path、new_file_name、archive_status = archived。不得调用 rename、remove_file、remove_dir 或 OpenOptions truncate。

源照片自身缺失或损坏时写 archive_status = missing 或 failed，把路径和原因加入 failed，并继续后续照片。目标目录无权限、磁盘空间不足或目标根目录失效属于批次级致命错误：记录当前项后停止后续复制，保留已成功结果，并把剩余项标记为“批次已停止，未执行”。

- [ ] **Step 4: 实现归档确认 UI**

用户先通过 dialog 选择 archiveRoot，再看到目标目录结构示例和“只复制，不删除原图”提示。默认归档当前选中照片；无选择时明确提示，不自动归档全部。

执行：

~~~powershell
cargo test --manifest-path src-tauri/Cargo.toml
npm.cmd run test -- --run
npm.cmd run build
~~~

Expected: 全部通过。

- [ ] **Step 5: 提交归档功能**

~~~powershell
git add -- pv-photo-ledger/src pv-photo-ledger/src-tauri/src
git diff --cached --name-only
git commit -m "feat: safely archive copied photos"
~~~

---

### Task 6: 导出 WPS/Excel 可读的施工照片台账

**Files:**
- Create: src/features/export/buildWorkbook.ts
- Create: src/features/export/buildWorkbook.test.ts
- Create: src/features/export/ExportLedgerButton.tsx
- Create: src/features/export/ExportLedgerButton.test.tsx
- Modify: src/lib/tauri.ts
- Modify: src-tauri/src/commands.rs
- Modify: src-tauri/src/lib.rs
- Modify: src/App.tsx

**Interfaces:**
- Consumes: 当前筛选后的 PhotoRecord[] 和用户选择的 .xlsx 保存路径。
- Produces: ArrayBuffer 工作簿；save_export_file(path: string, bytes: number[])。

- [ ] **Step 1: 写字段映射和排序失败测试**

buildWorkbook.test.ts 读取生成的 workbook，断言工作表名为 施工照片台账、列顺序完全是：

~~~ts
const headers = [
  "序号", "拍摄日期", "项目名称", "施工区域", "方阵", "施工工序",
  "施工单位", "照片说明", "原文件名", "新文件名", "照片路径", "备注",
];
~~~

两条乱序记录导出后按 capturedAt 升序、sequence 升序；archivedPath 有值时优先使用，否则使用 sourcePath；日期为 YYYY-MM-DD。

执行：

~~~powershell
npm.cmd run test -- --run
~~~

Expected: FAIL，buildWorkbook 不存在。

- [ ] **Step 2: 实现工作簿生成**

buildWorkbook 使用 XLSX.utils.json_to_sheet，设置：

~~~ts
worksheet["!autofilter"] = { ref: "A1:L1" };
worksheet["!freeze"] = { xSplit: 0, ySplit: 1 };
worksheet["!cols"] = [
  { wch: 8 }, { wch: 12 }, { wch: 24 }, { wch: 18 },
  { wch: 14 }, { wch: 18 }, { wch: 20 }, { wch: 36 },
  { wch: 28 }, { wch: 34 }, { wch: 60 }, { wch: 30 },
];
~~~

导出函数返回 XLSX.write(workbook, { bookType: "xlsx", type: "array" })。首版不嵌入图片。

- [ ] **Step 3: 实现安全保存和 UI**

Rust save_export_file：

- 扩展名必须为 .xlsx。
- parent 必须存在且为目录。
- 路径已存在时返回 FileAlreadyExists，不覆盖。
- 使用 OpenOptions::new().write(true).create_new(true)。
- write_all 后 sync_all。
- 失败时删除仅由本次 create_new 创建的不完整目标文件；绝不删除用户已有文件。

ExportLedgerButton 选择保存路径时默认文件名为 施工照片台账_YYYY-MM-DD.xlsx；无记录时禁用；保存成功显示具体路径。

执行：

~~~powershell
npm.cmd run test -- --run
cargo test --manifest-path src-tauri/Cargo.toml
npm.cmd run build
~~~

Expected: 全部通过，并用 WPS 手工打开一份测试导出文件确认中文、筛选和日期正常。

- [ ] **Step 4: 提交 Excel 导出**

~~~powershell
git add -- pv-photo-ledger/src pv-photo-ledger/src-tauri/src
git diff --cached --name-only
git commit -m "feat: export construction photo ledger to Excel"
~~~

---

### Task 7: 完成 Windows 打包、性能与验收

**Files:**
- Create: docs/USER_GUIDE.md
- Create: docs/ACCEPTANCE.md
- Create: tests/fixtures/README.md
- Modify: src-tauri/tauri.conf.json
- Modify: README.md
- Modify: package.json

**Interfaces:**
- Consumes: Tasks 1-6 的完整应用。
- Produces: Windows NSIS 安装包、用户指南、验收记录。

- [ ] **Step 1: 配置 Windows 构建**

tauri.conf.json 固定：

~~~json
{
  "$schema": "https://schema.tauri.app/config/2",
  "productName": "光伏施工照片台账",
  "version": "0.1.0",
  "identifier": "com.pvphotoledger.app",
  "build": {
    "beforeDevCommand": "npm.cmd run dev",
    "devUrl": "http://localhost:1420",
    "beforeBuildCommand": "npm.cmd run build",
    "frontendDist": "../dist"
  },
  "app": {
    "windows": [
      {
        "title": "光伏施工照片台账",
        "width": 1280,
        "height": 800,
        "minWidth": 1024,
        "minHeight": 680
      }
    ],
    "security": {
      "csp": "default-src 'self'; img-src 'self' data: asset: https://asset.localhost; style-src 'self' 'unsafe-inline'"
    }
  },
  "bundle": {
    "active": true,
    "targets": ["nsis"],
    "windows": {
      "webviewInstallMode": {
        "type": "downloadBootstrapper",
        "silent": true
      }
    }
  }
}
~~~

- [ ] **Step 2: 运行全量自动验证**

~~~powershell
npm.cmd run test -- --run
npm.cmd run build
cargo test --manifest-path src-tauri/Cargo.toml
cargo clippy --manifest-path src-tauri/Cargo.toml -- -D warnings
npm.cmd run tauri build
~~~

Expected: 所有命令退出码 0；生成 src-tauri\target\release\bundle\nsis\ 下的安装程序。

- [ ] **Step 3: 执行手工验收并记录**

docs/ACCEPTANCE.md 逐项记录日期、电脑环境、结果和证据路径：

- 导入至少 100 张真实或脱敏施工照片。
- 检查 EXIF 与文件时间回退。
- 批量编辑公共字段，逐张编辑说明。
- 重启应用确认 SQLite 数据恢复。
- 组合筛选和关键词搜索。
- 把一张源照片移走，确认显示 missing 且不丢台账。
- 向含同名文件的目录归档两次，确认源文件未变且目标无覆盖。
- 在 WPS 和 Microsoft Excel 打开导出文件。
- 在没有 Node/Rust 的 Windows 测试机安装、启动、卸载。

任何失败必须写实际错误和复现步骤，不得把未执行项标为通过。

- [ ] **Step 4: 编写用户指南**

docs/USER_GUIDE.md 包含安装、首次启动、导入、批量编辑、筛选、归档、导出、数据位置、备份和常见错误。明确说明卸载应用不会自动删除用户自行选择的归档照片；不得宣称数据库会自动云备份。

- [ ] **Step 5: 最终提交**

~~~powershell
git add -- pv-photo-ledger/docs/USER_GUIDE.md pv-photo-ledger/docs/ACCEPTANCE.md pv-photo-ledger/tests/fixtures/README.md pv-photo-ledger/src-tauri/tauri.conf.json pv-photo-ledger/README.md pv-photo-ledger/package.json
git diff --cached --name-only
git commit -m "docs: add Windows release and acceptance guide"
~~~

Expected: 暂存文件全部位于 pv-photo-ledger，.claude/settings.local.json 未提交。

---

## Final Verification Gate

在声称 V1 完成前，从 D:\Aicoding\pv-photo-ledger 重新运行：

~~~powershell
npm.cmd run test -- --run
npm.cmd run build
cargo test --manifest-path src-tauri/Cargo.toml
cargo clippy --manifest-path src-tauri/Cargo.toml -- -D warnings
npm.cmd run tauri build
git status --short
~~~

必须报告每条命令的真实结果、安装包完整路径，以及 git status 中属于用户的既有改动。不得因为安装包生成而忽略自动测试失败；不得清理 D:\Aicoding 中其他项目的未跟踪文件。
