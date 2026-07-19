# 光伏施工照片台账

## 产品范围

这是仅支持 Windows 的本地桌面应用。V1 只实现：批量导入 JPEG/JPG/PNG、编辑照片台账、筛选、复制归档、规范重命名和导出 Excel。

产品设计位于 `docs/superpowers/specs/2026-07-19-pv-photo-ledger-design.md`，实施步骤位于 `docs/superpowers/plans/2026-07-19-pv-photo-ledger-v1.md`。开始修改前先阅读这两份文档，并按实施计划逐项执行。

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
- React 组件不直接调用 Tauri `invoke`，统一经 `src/lib/tauri.ts`。
- Rust command 只做参数转换和调用服务；文件与数据库逻辑放在独立模块。
- DTO 在 Rust 使用 `serde(rename_all = "camelCase")`，与 TypeScript 字段完全一致。
- 保持文件职责单一，不在 `App.tsx` 堆积业务逻辑。
- 只修改当前项目，不修改 `D:\Aicoding` 下其他项目。
- 不执行 `git reset --hard`、`git clean`、`git push`、删除分支或递归删除。
- 每次提交前运行 `git status --short` 和 `git diff --cached --name-only`，确认只包含本任务文件。

## Git 工作流

- 稳定分支为 `main`，当前开发分支为 `codex/v1`。
- 功能开发在 `codex/v1` 完成，不直接修改 `main`。
- 未经用户明确许可，不添加远程仓库、不推送、不创建 Pull Request。
- `package-lock.json` 和 `src-tauri/Cargo.lock` 必须提交。
- `.claude/settings.local.json` 是本机权限配置，禁止提交。

## 验证命令

- `npm.cmd run test -- --run`
- `npm.cmd run build`
- `cargo test --manifest-path src-tauri/Cargo.toml`
- `cargo clippy --manifest-path src-tauri/Cargo.toml -- -D warnings`
- `npm.cmd run tauri build`

不得声称测试或构建通过，除非实际运行对应命令并看到成功结果。
