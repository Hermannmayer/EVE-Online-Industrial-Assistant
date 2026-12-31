# services.esi.esi_oauth_state

> 源文件 `services/esi/esi_oauth_state.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI OAuth 运行期表结构就绪缓存与刷新锁状态叶模块（零业务层依赖，供 db_backup 失效回调）。

## 函数

### `clear_ensured_paths`

```python
def clear_ensured_paths() -> None
```

清空已确认建表的数据库路径集合（恢复备份后必须调用）。

定义行：`13`
