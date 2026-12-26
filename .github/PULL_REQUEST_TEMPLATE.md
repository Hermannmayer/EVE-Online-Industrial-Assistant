## 变更说明

<!-- 说明用户可见结果、业务口径或工程约束；关联 Issue 请用 "Closes #123"。 -->

## 验证

<!-- 粘贴真实执行的命令与结果；写明已知失败或未验证项。 -->

- [ ] `uv run ruff check .`
- [ ] `uv run mypy . --ignore-missing-imports`
- [ ] 相关 `pytest`（前端/桌面改动分别通过 `tsc --noEmit`、`npm run build`）
- [ ] `uv run python scripts/check_docs_links.py`（如涉及文档）

## 风险与边界

- [ ] 无硬编码 Token、API key、用户数据库、个人本机路径或真实角色/库存数据。
- [ ] 无删除、跳过或放宽现有断言来换取绿色。
- [ ] 遵循分层边界与单文件 ≤800 行；`desktop-electron/src/` ≤1,000 行且无业务计算/数据库直连。
- [ ] 未执行未经当次授权的推送、打 tag、Release、部署或商店提交。
