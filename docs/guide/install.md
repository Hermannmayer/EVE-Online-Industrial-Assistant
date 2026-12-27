# 安装与启动

## 环境要求

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)**（Python 依赖管理）
- **Node.js 22+ 与 npm**（前端、Electron 壳与文档站）
- **Windows 10/11**（桌面发行目标；Python 后端、Web 前端和文档站可在 macOS/Linux 开发）

## 1. 安装依赖

```bash
git clone https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant.git
cd EVE-Online-Industrial-Assistant

# Python 依赖（含开发测试工具）
uv sync --dev

# Web 前端依赖与生产构建
cd web
npm ci
npm run build
cd ..

# Electron 壳依赖与编译
cd desktop-electron
npm ci
npm run build
cd ..
```

## 2. 启动应用

推荐使用联调脚本，它会启动 Vite Dev Server、Electron 主进程与本地 FastAPI Sidecar：

```bash
cd desktop-electron
npm run dev
```

仅调试 Python 后端时：

```bash
# 动态端口；就绪后 stdout 输出 {"ready": true, "port": N}
uv run python api/server.py --token dev-token

# 指定端口便于浏览器调试
uv run python api/server.py --port 8765
```

::: info 数据初始化
首次启动会创建或迁移本地 SQLite 数据库。公共 SDE、市场价格与可选 AI 配置均由用户在应用内主动触发更新或配置；未登录也可使用本地计算与公共数据。
:::

## 3. 打包 Windows 安装包（可选）

```bash
# 1. 构建前端
cd web && npm ci && npm run build && cd ..

# 2. 准备嵌入式 Python + 生产依赖 + 后端源码 + web/dist
uv run python scripts/bundle_python_sidecar.py

# 3. 产出 NSIS 安装包、MSIX/APPX 与 latest.yml
cd desktop-electron
npx electron-builder --win --config electron-builder.yml --publish never
```

版本号以 `core/version.py` 为单一来源；可用 `uv run python scripts/sync_desktop_version.py` 同步桌面壳 `package.json` 与 `package-lock.json`。

## 故障排除

### 前端或桌面壳启动失败

确认 Node.js 为 22+，并在 `web/` 与 `desktop-electron/` 分别重新执行 `npm ci`；改完前端代码后先执行 `npm run build`，或使用 `npm run dev` 由联调脚本启动 Vite。

### Python 依赖或类型检查失败

执行 `uv sync --dev` 后重新运行命令。项目要求 Python 3.12+，不要在系统 Python 中混装依赖。

### 数据未初始化

在应用内打开数据同步中心或初始化向导，按提示拉取 SDE 与市场价格。`user.db` 保存用户数据，重置前请先备份。
