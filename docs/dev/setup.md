# 开发环境

## 前置条件

| 工具 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.12+（CI 覆盖 3.12–3.14） | FastAPI、Sidecar 与领域服务 |
| uv | 最新稳定版 | Python 依赖/锁文件管理 |
| Node.js / npm | 22+ | React 前端、Electron 壳与文档站 |
| Git | 2.30+ | 版本控制 |

Windows 是桌面发行目标；Python 后端、前端构建与测试可在 Linux/macOS 进行。

## 三步启动

```bash
# 1. Python 依赖
uv sync --dev

# 2. 前端依赖与构建
cd web && npm ci && npm run build && cd ..

# 3. Electron 壳依赖与编译
cd desktop-electron && npm ci && npm run build && cd ..
```

### 桌面联调

```bash
cd desktop-electron
npm run dev
```

`scripts/dev.cjs` 会启动 Vite Dev Server、等待 `127.0.0.1:5173` 就绪后启动 `electron . --dev`。Electron 主进程会拉起仓库 `.venv` 中的 Python 后端 `api/server.py`，解析动态端口 JSON 并将本地 API 地址与一次性 token 注入 preload。

如需指定 Python，可设置环境变量 `EVE_PYTHON` 指向解释器可执行文件。

### 仅后端 / 仅前端

```bash
# 后端：默认端口 0 动态分配，stdout 打印 {"ready": true, "port": N}
uv run python api/server.py --token dev-token

# 固定端口调试
uv run python api/server.py --port 8765

# 前端开发服务器（另一个终端）
cd web
npm run dev
```

启用 token 后，除 `/api/health`、`/api/icons/` 与静态资源外，`/api/*` 需要请求头 `X-App-Token`。SSE `/api/events/stream` 使用前端 `apiEventSourceUrl` 附加的 `token` 查询参数。

## Sidecar 打包

```bash
# 需要先构建 web/dist
cd web && npm ci && npm run build && cd ..
uv run python scripts/bundle_python_sidecar.py
```

脚本从 Astral `python-build-standalone` 下载对应平台解释器，用 `uv pip install --target` 安装 `pyproject.toml` 生产依赖，并复制后端与前端产物到 `desktop-electron/resources/backend`。可用 `--python-dir` 或 `--archive` 复用离线资产，用 `--skip-deps` 仅验证复制流程。

Electron 安装包配置见 `desktop-electron/electron-builder.yml`，发布流程见 `.github/workflows/release.yml`。

## 质量门禁

```bash
uv run ruff check .
uv run mypy . --ignore-missing-imports
uv run pytest tests/ -q -n auto --maxfail=5

cd web && npx tsc --noEmit && npm run build
cd desktop-electron && npx tsc --noEmit && npm run build
uv run python scripts/check_docs_links.py
```

提交前还建议运行 `pre-commit run --all-files`，检查导入排序、格式、YAML、尾随空白、大文件与文档链接。`scripts/run_tests.sh [fast|validate|target|full]` 提供项目内测试入口。

## 代码约束

- `domain/` 纯业务公式；`services/` 顶层只保留 `__init__.py`，新服务进入业务域子包。
- 数据库 schema 变更集中在 `services/infra/schema_migrations.py`，只对 `user.db` 做版本化迁移。
- 单文件硬上限 800 行；`desktop-electron/src/` 总行数 ≤1,000，且不得包含 EVE 业务计算或数据库直连。
- 颜色 token、领域公式和数据库访问遵循 [architecture.md](architecture.md) 中的分层方向。
- 禁止提交真实 ESI token、API key、用户数据库、角色隐私或本机绝对路径。
- 默认不新增测试；修 bug 时补一条最小复现回归。不得改断言/跳过测试来掩盖失败。
- 提交信息使用中文 Conventional Commits；推送、打 tag、触发 Release 或上线须当次明确授权。

更多规范见 [testing.md](testing.md)、[contribution.md](contribution.md) 与 [decisions.md](decisions.md)。
