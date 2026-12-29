# EVE Online 工业助手 宣传片工程基建（Remotion）

本目录是完全独立的 **60 秒莱茵生命中英双语宣传片** 工程基建，与主程序 `web/`、`desktop-electron/` 解耦，不会增加安装包体积。

> 当前仅搭建好工程骨架、主题色板、可编辑双语文案与脚本，**尚未剪辑/渲染成片**。

## 目录说明

- `src/theme.ts`：与 `web/src/styles/rhine.css` 1:1 对齐的莱茵生命暗/亮双主题色板与时间轴常量（1920×1080 @ 60fps，共 3600 帧）。
- `src/i18n.ts`：**直接修改此文件即可调整中英文各幕标题、副标题与旁白文案**。
- `src/PromoVideo.tsx`：6 幕分镜骨架组件（开场 / 开箱秒启 / 制造核心 / 市场与跑商 / 双主题置顶小窗 / 开源收尾）。
- `scripts/sync_screenshots.mjs`：将 `docs/public/screenshots/` 的中英文高清图同步到 `public/screenshots/`（已被 `.gitignore` 忽略）。
- `scripts/generate_voiceover.py`：使用 `edge-tts` 合成中英文旁白音频。

## 常用命令

```bash
cd promo-video
npm install

# 同步最新演示截图素材
npm run sync:screenshots

# 类型检查
npm run typecheck

# 打开交互式预览编辑器（调整文案/分镜/时间轴）
npm run studio

# 后续确认文案与剪辑完成后渲染成片（输出至已忽略的 out/ 目录）
npm run render:zh
npm run render:en
```
