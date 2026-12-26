# services.ai.tools.__init__

> 源文件 `services/ai/tools/__init__.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具层：模型能看到的唯一数据入口。

`call()` 返回统一信封 `&#123;ok, data, meta&#123;rows, truncated, source, as_of&#125;&#125;`，`as_of` 必带。
handler 必须只读（有静态测试扫描写 SQL）；参数先按 JSON Schema 校验再进 handler。
本模块不提供任何执行 SQL 的工具。

_（此模块无可公开的类或函数）_
