# 参与贡献

感谢你帮助改进 EVE Online 商人助手。提交 Issue/PR 前，请先确认你的改动符合本地优先、可审计与零静默错误原则。

## 本地开发

```bash
uv sync --dev
cd web && npm ci && npm run build && cd ..
cd desktop-electron && npm ci && npm run build && cd ..
uv run python api/server.py --token dev-token
```

完整开发/联调说明见 [docs/dev/setup.md](docs/dev/setup.md)；桌面联调可在 `desktop-electron` 下执行 `npm run dev`。

## 代码红线

1. **先复用再实现**：仓库已有实现 → 已依赖库 → 标准库 → 成熟开源；新增依赖须先讨论。
2. **业务计算只在 Python 领域/服务层**：`desktop-electron/src/` 不得写入 EVE 公式、数据库访问或业务规则。
3. **分层单向依赖**：`domain/` 不依赖数据访问；`api/` 只编排；`services/` 顶层只保留 `__init__.py`，新服务进入对应域子包。
4. **单文件硬上限 800 行**：继续膨胀时按现有 `hooks/`、`components/`、域子包模式拆分。
5. **数据安全**：禁止提交真实 ESI token、API key、用户数据库、角色/库存/钱包截图或个人路径。测试用临时库与合成数据。
6. **测试纪律**：不要删除、跳过或改写现有断言来获得绿色；失败先定位根因，除明确缺陷回归外默认不新增测试。
7. **提交**：使用中文 Conventional Commits，例如 `fix(api): ...`；本地提交可以，推送、打 tag、触发 Release 或上线须当次明确授权。

## PR 检查清单

- [ ] 改动范围聚焦，没有无关格式化或行为变更。
- [ ] 新增/修改文件满足分层规则、命名与 ≤800 行上限。
- [ ] 没有硬编码凭据、用户数据、本机绝对路径或调试残留。
- [ ] 已运行 `uv run ruff check .`、`uv run mypy . --ignore-missing-imports`。
- [ ] 已运行相关 pytest；前端改动通过 `npx tsc --noEmit` 与 `npm run build`；桌面壳改动通过 `npx tsc --noEmit`。
- [ ] 文档/链接已同步，`uv run python scripts/check_docs_links.py` 通过。
- [ ] PR 描述写明真实测试结果；已知失败/未验证项如实列出。
- [ ] 如涉及打包、签名或权限，已阅读 `CODE_SIGNING_POLICY.md` 并说明影响。

## 安全披露

不要在公开 Issue 中粘贴 token、私钥、可利用的详细漏洞载荷或真实用户数据。安全相关内容请通过仓库 Security 渠道私下联系维护者，待修复后再公开。
