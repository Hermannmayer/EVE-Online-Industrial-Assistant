# services.ai.ai_settings

> 源文件 `services/ai/ai_settings.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 配置、安全凭据存储与本地推理探测。

密钥存储优先级：Windows DPAPI → 系统 keyring（如已安装）→ base64 降级（记警告）。
支持本地回环（含 IPv6 ::1）零密钥推理、可选局域网私网放行与 DNS 重绑定 SSRF 校验。

## 函数

### `is_loopback_url`

```python
def is_loopback_url(url: str) -> bool
```

判断 URL 是否指向本机回环（127.0.0.1 / localhost / ::1）。

定义行：`70`

### `mask_key`

```python
def mask_key(api_key: str) -> str
```

把 Key 打码成 `sk-…abcd`；短到没法打码时只回对应数量的点。

定义行：`182`

### `_win32_available`

```python
def _win32_available() -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`199`

### `_protect`

```python
def _protect(raw: bytes) -> bytes | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`203`

### `_unprotect`

```python
def _unprotect(blob: bytes) -> bytes | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`223`

### `_keyring_set`

```python
def _keyring_set(plain: str, account: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`243`

### `_keyring_get`

```python
def _keyring_get(account: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`254`

### `secret_storage_mode`

```python
def secret_storage_mode() -> str
```

探测当前环境可用的密钥落盘模式：``dpapi`` / ``keyring`` / ``plaintext_b64``。

定义行：`264`

### `encrypt_secret`

```python
def encrypt_secret(plain: str, *, account: str=_KEYRING_ACCOUNT) -> str
```

明文 → 可落盘字符串（DPAPI → keyring → base64 降级）。

定义行：`279`

### `decrypt_secret`

```python
def decrypt_secret(token: str) -> str
```

落盘字符串 → 明文；无法识别或解密失败返回空串。

定义行：`296`

### `_check_ip_allowed`

```python
def _check_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_lan: bool, allow_fake_ip: bool=False) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`320`

### `validate_base_url`

```python
def validate_base_url(url: str, *, allow_lan: bool=False) -> str
```

校验 AI Base URL：默认放行 https:// 与回环 http://127.0.0.1 / localhost / [::1]。

定义行：`329`

### `_redact_url_for_log`

```python
def _redact_url_for_log(raw: str) -> str
```

脱敏日志中的 URL：剥离 userinfo、query 与 fragment，避免凭据泄露。

定义行：`338`

### `verify_resolved_host`

```python
def verify_resolved_host(url: str, *, allow_lan: bool=False) -> list[str]
```

请求发出前做 DNS 解析核验并返回已校验 IP 列表，供传输层固定连接防 DNS 重绑定。

定义行：`357`

### `detect_local_providers`

```python
def detect_local_providers(timeout: float=0.5) -> list[dict[str, Any]]
```

500ms 短超时探测本机 Ollama (11434) 与 LM Studio (1234)，返回已发现的服务列表。

定义行：`368`

### `_raw_section`

```python
def _raw_section() -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`398`

### `_safe_float`

```python
def _safe_float(val: Any, default: float) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`404`

### `_safe_int`

```python
def _safe_int(val: Any, default: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`412`

### `load_ai_config`

```python
def load_ai_config() -> AiConfig
```

读配置。任何字段缺失/类型不对都回落到默认值，不抛异常。

定义行：`419`

### `save_ai_config`

```python
def save_ai_config(config: AiConfig) -> None
```

写配置。只覆盖 `ai` 这一段，其它设置原样保留。

定义行：`471`

### `is_configured`

```python
def is_configured() -> bool
```

是否已完成可用配置（云端需 Key，本地 Ollama/LM Studio 无需 Key）。

定义行：`506`

## 类

### `class AiConfig`

一次对话需要的全部配置（不可变，改配置就换一个新实例）。

定义行：`87`

#### 方法

##### `effective_context_window`

```python
def effective_context_window(self) -> int
```

当前模型实际生效的上下文窗口（用户手填 > `/models` 实测 > LiteLLM 规格表 > 128K）。

定义行：`128`
##### `effective_protocol`

```python
def effective_protocol(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`138`
##### `requires_api_key`

```python
def requires_api_key(self) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`149`
##### `configured`

```python
def configured(self) -> bool
```

云端需填 Key；本地回环/Ollama/LM Studio 只需有 base_url 与 model。

定义行：`158`
##### `as_dict`

```python
def as_dict(self) -> dict[str, Any]
```

给 QML 的只读视图（不含明文 Key）。

定义行：`164`

### `class _DataBlob`（继承 `ctypes.Structure`）

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`195`
