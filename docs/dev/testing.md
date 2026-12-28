# 测试与质量门禁指南

本文说明 **EVE Online Industrial Assistant** 当前的测试体系、分层纪律与 CI 门禁。项目已全面迁移至 **Python FastAPI + React 19 (TypeScript) + 极薄 Electron 壳**，不再包含 QML/PySide6 桌面端测试。

## 测试分层与目录

| 端 | 目录 | 框架 | 关注点 |
| --- | --- | --- | --- |
| Python 后端 | `tests/` | `pytest` + `pytest-xdist` | 核心算法、BOM/成本/评分计算、缓存失效、数据库迁移、架构红线 |
| Python Web API | `tests/web_api/` | `pytest` + FastAPI `TestClient` | 路由契约、输入边界、持久化回读、SSE 与错误处理（标记 `@pytest.mark.web_api`） |
| React 19 前端 | `web/src/**/__tests__/*.{test,spec}.{ts,tsx}` | `vitest` + Testing Library (`jsdom`) | 纯格式化/计算、Store、Hook 竞态守卫、交互与组件状态流 |
| Electron 桌面壳 | `desktop-electron/src/__tests__/*.test.ts` | `vitest` (Node) | IPC 通道契约、外链安全、窗口隔离策略、Sidecar 启动与老数据迁移 |

## 常用本地验收命令

```bash
# 1. Python 代码规范、类型与仓库门禁
uv run ruff check .
uv run mypy . --ignore-missing-imports
uv run python scripts/check_version.py
uv run python scripts/check_docs_links.py
uv run python scripts/check_i18n_keys.py

# 2. Python 全量单元测试与 Web API 测试（禁用本地跑测账本闸门）
EVE_TEST_LEDGER=0 uv run pytest tests/ -q -n auto

# 3. React 19 前端
cd web && npm run typecheck && npm run test && npm run build

# 4. Electron 桌面壳
cd desktop-electron && npm run typecheck && npm run test
```

## CI 门禁（`.github/workflows/ci.yml`）

每次推送 `main`/`develop` 或向 `main` 提交 PR 时，CI 并行运行 **4 个 job**：

1. **`test`**（Ubuntu，Python 3.12 / 3.13 / 3.14 矩阵）：
   - `uv run ruff check .`
   - `uv run mypy . --ignore-missing-imports`
   - `EVE_TEST_LEDGER=0 uv run pytest tests/ -q -n auto --maxfail=5`
   - `uv run python scripts/check_docs_links.py`
   - `uv run python scripts/check_i18n_keys.py`
2. **`frontend-check`**（Ubuntu，Node 22，`web/`）：
   - `npm ci` → `npm run typecheck` → `npm run test` → `npm run build`
3. **`desktop-electron-check`**（Ubuntu，Node 22，`desktop-electron/`）：
   - `npm ci` → `npx tsc --noEmit` → `npm run test`
4. **`version-check`**（Ubuntu，Python 3.12，完整历史 + tag）：
   - `python scripts/check_version.py`

## 架构与测试质量红线

- **反水测试原则**：禁止只断言 `expect(mockFetch).toHaveBeenCalled()` 的镜像 Mock 测试；禁止测 Tailwind class 名或空壳烟雾渲染；Web API 测试必须校验业务状态码、关键字段与持久化回读，而非仅断言 `status_code == 200`。
- **架构门禁**（`tests/test_architecture_gates.py`）：
  - `services/` 顶层模块分组约束；
  - 核心流水线禁止单行静默吞异常；
  - 单文件行数上限（800 行，只减不增白名单）；
  - `desktop-electron/src/*.ts` 总行数 ≤ 1,000 行；
  - 打包运行态与发版防呆不变量（`EVE_ASSISTANT_APP_ROOT` 指向 `userData`、禁用双更新器、`release.yml` 仅限 `v*.*.*` tag / `workflow_dispatch` 触发、`upload_to_vcs_release = false`）。
- **双语门禁**（`scripts/check_i18n_keys.py`）：
  - 校验 `zh-CN` / `en-US` key 对齐与静态 `t(...)` 引用完整；
  - 校验 `web/src/**/*.tsx` 与 `web/src/**/*.ts`（排除 `i18n/`、测试、`*.generated.ts`）硬编码中文只减不增（基线：`scripts/i18n_zh_baseline.json`）。
- **发版前实机闭环**：源码级单测与 Ubuntu CI 无法覆盖 Windows 安装目录只读权限、NSIS 覆盖升级与国内无代理网络。正式打 `v*.*.*` tag 前，须先手动触发 `Release (dry_run=true)` 并在 Windows Sandbox 中按 `AGENTS.md` 第 9 节完成 5 步验收。
