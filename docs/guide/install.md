# 安装与启动

## 普通玩家安装（推荐）

1. 前往 [GitHub Releases 最新版本](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) 下载：
   - **Windows 安装版（推荐）**：`EVE-Industrial-Assistant-*-x64.exe`（基于 **Inno Setup 6**，免 UAC 每用户安装，支持自定义目录；覆盖升级自动关闭旧进程与残留 `python.exe`，并完整保留 `userData` 中的个人数据）。
   - **免安装便携版**：`EVE-Industrial-Assistant-*-x64-portable.zip`（解压即可运行）。
2. 双击启动：
   - 内置完整 **SDE 静态种子库** 与 **图标种子包**（含国内镜像回退），冷启动按引导即可完成本地初始化。
   - **无需登录 EVE 账号**，开箱即可离线体验全部公共市场查询、估值与制造利润计算。
3. **按需绑定 ESI（可选）**：
   - 需要自动同步角色蓝图、资产、钱包与订单时，在 **设置 → 角色配置** 中通过 EVE 官方 OAuth 完成授权即可。

::: tip 关于 Windows SmartScreen 提示
本项目完全开源，全部发行包均由 GitHub Actions 自动构建（可在 Release 页核对 `SHA256SUMS.txt`）。由于社区开源项目未购买商业 EV 代码签名证书，首次运行若弹出「Windows 已保护你的电脑」，点击 **「更多信息」→「仍要运行」** 即可。
:::

## 从源码运行（开发者）

### 环境要求

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)**（Python 依赖管理）
- **Node.js 22+ 与 npm**（前端、Electron 壳与文档站）
- **Windows 10/11**（桌面发行目标；Python 后端、Web 前端和文档站可在 macOS/Linux 开发）

### 1. 安装依赖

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

### 2. 启动联调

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

### 3. 打包 Windows 安装包（Inno Setup 6）

```bash
# 1. 构建前端
cd web && npm ci && npm run build && cd ..

# 2. 准备嵌入式 Python + 生产依赖 + 后端源码 + web/dist
uv run python scripts/bundle_python_sidecar.py

# 3. 解包 Electron 应用并编译 Inno Setup 6 安装包与便携版 .zip
cd desktop-electron
npm run dist:win
```

版本号以 `core/version.py` 为单一来源；可用 `uv run python scripts/sync_desktop_version.py` 同步桌面壳与前端 `package.json` / `package-lock.json`。

## 故障排除

### 前端或桌面壳启动失败

确认 Node.js 为 22+，并在 `web/` 与 `desktop-electron/` 分别重新执行 `npm ci`；改完前端代码后先执行 `npm run build`，或使用 `npm run dev` 由联调脚本启动 Vite。

### Python 依赖或类型检查失败

执行 `uv sync --dev` 后重新运行命令。项目要求 Python 3.12+，不要在系统 Python 中混装依赖。
