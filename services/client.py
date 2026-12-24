"""
共享 HTTP 客户端 — 所有 worker 统一使用
"""

import asyncio
import json
import threading
import time

import aiohttp

from core.logger import log


class RateLimiter:
    """异步令牌桶限流器 — 按路由所属限流组排队，超发时等待。

    用法：请求前 `await limiter.acquire()`。rate 为每秒令牌数，
    burst 为瞬时突发上限（桶容量）。

    用 threading.Lock 保护令牌更新：不绑定事件循环（模块级单例可被
    多个 asyncio.run 复用，重试不会抛 "bound to a different event loop"），
    同时线程安全。
    """

    def __init__(self, rate: float = 20.0, burst: int = 40):
        self._rate = rate
        self._burst = burst
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._lock = threading.Lock()

    async def acquire(self) -> None:
        """原子预占一个令牌（不足时计算错峰等待时长并在锁外休眠，避免惊群效应）"""
        with self._lock:
            now = time.monotonic()
            self._tokens = min(self._burst, self._tokens + (now - self._updated) * self._rate)
            self._updated = now
            self._tokens -= 1.0
            wait = -self._tokens / self._rate if self._tokens < 0.0 else 0.0
        if wait > 0.0:
            await asyncio.sleep(wait)

    @property
    def rate(self) -> float:
        return self._rate


# 全应用共享的 ESI 令牌桶：多个步骤并行下载时（prices/implants/rigs/industry），
# 所有 APIClient 共用同一个桶，避免对 esi.evetech.net 的合速率超过 20 req/s 触发 429 雪崩。
GLOBAL_ESI_LIMITER = RateLimiter(rate=20.0, burst=40)

#: `market-order` 限流组（`/markets/{region_id}/orders`）独立建桶（02-05）：
#: 官方实测 `X-Ratelimit-Limit: 12000/15m`、每个 2XX `X-Ratelimit-Used: 2`
#: ⇒ 持续上限 = 12000 ÷ 2 ÷ 900 ≈ **6.67 req/s**，旧的 20 req/s 是它的 3 倍。
MARKET_ORDER_LIMITER = RateLimiter(rate=12000 / 2 / 900, burst=40)


def _is_market_order_url(url: str) -> bool:
    """订单路由（归 `market-order` 组，2 tokens/2XX）；history/prices 等不归组。"""
    return "/markets/" in url and "/orders" in url


def _rate_remaining(headers) -> int | None:
    """`X-Ratelimit-Remaining` → int（缺失/非法 → None）。"""
    try:
        return int(headers.get("X-Ratelimit-Remaining"))
    except (TypeError, ValueError):
        return None


def _rate_reset_seconds(headers) -> int | None:
    """`X-Ratelimit-Reset`（距窗口重置的秒数）→ int（缺失/非法 → None）。"""
    try:
        return int(float(headers.get("X-Ratelimit-Reset")))
    except (TypeError, ValueError):
        return None


def _error_limit_remain(headers) -> int | None:
    """`X-ESI-Error-Limit-Remain` → int（缺失/非法 → None）。"""
    try:
        return int(headers.get("X-ESI-Error-Limit-Remain"))
    except (TypeError, ValueError):
        return None


def _error_limit_reset(headers) -> int | None:
    """`X-ESI-Error-Limit-Reset`（距错误窗口重置的秒数）→ int（缺失/非法 → None）。"""
    try:
        return int(float(headers.get("X-ESI-Error-Limit-Reset")))
    except (TypeError, ValueError):
        return None


class _NonRetryableError(aiohttp.ClientError):
    """确定性不可重试错误（如长 429）。"""


class APIClient:
    """异步 HTTP 客户端（含重试、并发控制、按限流组排队）"""

    def __init__(
        self,
        concurrency: int = 20,
        timeout: int = 30,
        user_agent: str = "EveApp/1.0",
        retries: int = 3,
        limiter: RateLimiter | None = None,
    ):
        self._concurrency = concurrency
        self._timeout = aiohttp.ClientTimeout(total=timeout, sock_connect=10, sock_read=20)
        self._user_agent = user_agent
        self._retries = retries
        self.session: aiohttp.ClientSession | None = None
        self.semaphore: asyncio.Semaphore | None = None
        # ESI 全局限流（进程内全部请求共享同一个限流器，可传入独立实例供测试）
        self._limiter = limiter if limiter is not None else GLOBAL_ESI_LIMITER

    @property
    def limiter(self) -> RateLimiter:
        """共享限流器 — worker 直接用它保护裸请求"""
        return self._limiter

    def _limiter_for(self, url: str) -> RateLimiter:
        """按 URL 选限流桶：订单路由走 `market-order` 组（02-05），其余用注入/全局桶。

        注入了自定义 limiter（测试/隔离场景）时一律用它，保证替身行为可预测。
        """
        if self._limiter is GLOBAL_ESI_LIMITER and _is_market_order_url(url):
            return MARKET_ORDER_LIMITER
        return self._limiter

    async def __aenter__(self):
        self.semaphore = asyncio.Semaphore(self._concurrency)
        connector = aiohttp.TCPConnector(limit=max(self._concurrency * 2, 32), ttl_dns_cache=300)
        self.session = aiohttp.ClientSession(
            trust_env=True,
            timeout=self._timeout,
            connector=connector,
            headers={
                "Accept": "application/json",
                "User-Agent": self._user_agent,
            },
        )
        return self

    async def __aexit__(self, *exc):
        if self.session:
            await self.session.close()

    @staticmethod
    async def _handle_rate_limit(resp: aiohttp.ClientResponse):
        """处理 ESI 429 限流（02-05）。

        `Retry-After` 是「令牌回填所需秒数」，最大可到窗口 900s（旧实现封顶 120s →
        等完再 429）。这里：优先 Retry-After，缺失时用 `X-Ratelimit-Reset`；上限 900s；
        **超过 300s 不阻塞傻等**——抛 ClientError 让调用方把本轮标失败/报错（与三态模型联动）。
        """
        retry_after = resp.headers.get("Retry-After")
        if retry_after is not None and str(retry_after).isdigit():
            wait = int(retry_after)
        else:
            wait = _rate_reset_seconds(resp.headers) or 30
        wait = max(1, min(wait, 900))
        if wait > 300:
            log.warning("ESI 429 要求等待 %ss（>300s），本轮不阻塞、按失败处理", wait)
            raise _NonRetryableError(f"rate limited, retry-after={wait}s")
        await asyncio.sleep(wait)

    @staticmethod
    async def _handle_error_limit(url: str, resp: aiohttp.ClientResponse) -> None:
        """检查 `X-ESI-Error-Limit-Remain/Reset` 与 HTTP 420，触发退避。"""
        remain = _error_limit_remain(resp.headers)
        reset = _error_limit_reset(resp.headers)
        if resp.status == 420:
            wait = max(1, min(reset or 30, 300))
            log.warning("ESI 420 错误限流触发，等待 %ss 后重试: %s", wait, url)
            await asyncio.sleep(wait)
        elif remain is not None and remain <= 20:
            wait = max(1, min(reset or 5, 60)) if remain <= 5 else min(max(1, reset or 1), 5)
            log.warning("ESI 错误配额余量低 (remain=%s, reset=%ss)，退避 %ss: %s", remain, reset, wait, url)
            await asyncio.sleep(wait)

    @staticmethod
    def _calc_rate_limit_wait(resp: aiohttp.ClientResponse) -> float:
        retry_after = resp.headers.get("Retry-After")
        if retry_after is not None and str(retry_after).isdigit():
            wait = int(retry_after)
        else:
            wait = _rate_reset_seconds(resp.headers) or 30
        wait = max(1, min(wait, 900))
        if wait > 300:
            log.warning("ESI 429 要求等待 %ss（>300s），本轮不阻塞、按失败处理", wait)
            raise _NonRetryableError(f"rate limited, retry-after={wait}s")
        return float(wait)

    @staticmethod
    def _calc_error_limit_wait(url: str, resp: aiohttp.ClientResponse) -> float:
        remain = _error_limit_remain(resp.headers)
        reset = _error_limit_reset(resp.headers)
        if resp.status == 420:
            wait = max(1, min(reset or 30, 300))
            log.warning("ESI 420 错误限流触发，等待 %ss 后重试: %s", wait, url)
            return float(wait)
        if remain is not None and remain <= 20:
            wait = max(1, min(reset or 5, 60)) if remain <= 5 else min(max(1, reset or 1), 5)
            log.warning("ESI 错误配额余量低 (remain=%s, reset=%ss)，退避 %ss: %s", remain, reset, wait, url)
            return float(wait)
        return 0.0

    def _inspect_response(self, url: str, resp: aiohttp.ClientResponse) -> tuple[str, float]:
        """非阻塞检查响应状态并返回 `(state, backoff_seconds)`，供调用方释放连接与信号量后再 sleep。"""
        self._note_rate_headers(url, resp.headers)
        wait = self._calc_error_limit_wait(url, resp)
        if resp.status == 429:
            wait = max(wait, self._calc_rate_limit_wait(resp))
            return "retry", wait
        if resp.status == 420:
            return "retry", wait
        if resp.status == 404:
            return "not_found", wait
        if resp.status in (400, 401, 403):
            log.warning("ESI 确定性客户端错误 HTTP %s（不重试）: %s", resp.status, url)
            return "client_error", wait
        resp.raise_for_status()
        return "ok", wait

    async def _check_response_status(self, url: str, resp: aiohttp.ClientResponse) -> str:
        """统一处理限流头、420/429 退避、404 与确定性 400/401/403。"""
        state, wait = self._inspect_response(url, resp)
        if wait > 0:
            await asyncio.sleep(wait)
        return state

    @staticmethod
    def _note_rate_headers(url: str, headers) -> None:
        """读 `X-Ratelimit-*`（02-05）：余量低时告警，便于定位「快打满」的批次。"""
        remaining = _rate_remaining(headers)
        if remaining is None:
            return
        if remaining <= 20:
            log.warning(
                "ESI 限流余量低：remaining=%s reset=%ss url=%s",
                remaining,
                _rate_reset_seconds(headers),
                url,
            )

    async def fetch(self, url: str) -> dict | None:
        """GET 请求，返回解析后的 JSON，404/超时/不可重试错误返回 None"""
        for attempt in range(self._retries):
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        state, wait_sec = self._inspect_response(url, resp)
                        if state == "ok":
                            text = await resp.text()
                            if not text.strip():
                                return None
                            parsed = json.loads(text)
                            result = parsed if isinstance(parsed, dict) else None
                        else:
                            result = None
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    if attempt + 1 < self._retries:
                        continue
                    return None
                if state in ("not_found", "client_error"):
                    return None
                return result
            except _NonRetryableError:
                return None
            except json.JSONDecodeError:
                log.warning("ESI 响应 JSON 解析失败: %s", url)
                return None
            except (TimeoutError, aiohttp.ClientError):
                if attempt + 1 >= self._retries:
                    return None
                await asyncio.sleep(min(2**attempt, 5))
        return None

    async def fetch_raw(self, url: str) -> list | None:
        """GET 请求，返回原始 JSON（列表响应，如订单簿页），404/超时/不可重试错误返回 None"""
        for attempt in range(self._retries):
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        state, wait_sec = self._inspect_response(url, resp)
                        if state == "ok":
                            text = await resp.text()
                            if not text.strip():
                                return None
                            parsed = json.loads(text)
                            result = parsed if isinstance(parsed, list) else None
                        else:
                            result = None
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    if attempt + 1 < self._retries:
                        continue
                    return None
                if state in ("not_found", "client_error"):
                    return None
                return result
            except _NonRetryableError:
                return None
            except json.JSONDecodeError:
                log.warning("ESI 响应 JSON 解析失败: %s", url)
                return None
            except (TimeoutError, aiohttp.ClientError):
                if attempt + 1 >= self._retries:
                    return None
                await asyncio.sleep(min(2**attempt, 5))
        return None

    async def fetch_state(self, url: str) -> tuple[int | None, list | None, dict]:
        """GET 列表响应，返回**三态**（02-08）：

        - `(200, list, headers)`：成功（`list` 可能是 `[]`，那是**合法空**）；
        - `(404, None, headers)`：资源不存在（不重试）；
        - `(None, None, {})`：429 重试耗尽 / 400/401/403 / 5xx / 网络 / 超时 / 非列表或非法载荷。

        与 `fetch_raw` 的区别：不把「失败」和「空数组」压平成同一个 `None`，
        用户可见的读端（订单详情/定向刷新）才能分别显示「空」与「拉取失败」。
        headers 供调用方读 `X-Pages`（02-11 分页）。
        """
        for attempt in range(self._retries):
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                status_code = 0
                headers: dict = {}
                text = ""
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        headers = dict(resp.headers)
                        status_code = int(resp.status)
                        state, wait_sec = self._inspect_response(url, resp)
                        if state == "ok":
                            text = await resp.text()
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    if attempt + 1 < self._retries:
                        continue
                    return None, None, {}
                if state == "not_found":
                    return 404, None, headers
                if state == "client_error":
                    return None, None, {}
                if not text.strip():
                    return status_code, [], headers
                parsed = json.loads(text)
                if not isinstance(parsed, list):
                    log.warning("ESI 列表接口返回非列表载荷 (%s): %s", type(parsed).__name__, url)
                    return None, None, {}
                return status_code, parsed, headers
            except _NonRetryableError:
                return None, None, {}
            except json.JSONDecodeError:
                log.warning("ESI 响应 JSON 解析失败: %s", url)
                return None, None, {}
            except (TimeoutError, aiohttp.ClientError):
                if attempt + 1 >= self._retries:
                    return None, None, {}
                await asyncio.sleep(min(2**attempt, 5))
        return None, None, {}

    async def get_headers(self, url: str) -> dict[str, str] | None:
        """GET 请求，返回响应头（X-Pages 等）；非 200 返回 None"""
        for attempt in range(self._retries):
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                headers: dict[str, str] = {}
                resp_status = 0
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        resp_status = int(resp.status)
                        headers = dict(resp.headers)
                        self._note_rate_headers(url, resp.headers)
                        wait_sec = self._calc_error_limit_wait(url, resp)
                        if resp_status == 429:
                            wait_sec = max(wait_sec, self._calc_rate_limit_wait(resp))
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if resp_status in (420, 429):
                    if attempt + 1 < self._retries:
                        continue
                    return None
                if resp_status != 200:
                    return None
                return headers
            except _NonRetryableError:
                return None
            except (TimeoutError, aiohttp.ClientError):
                if attempt + 1 >= self._retries:
                    return None
                await asyncio.sleep(min(2**attempt, 5))
        return None

    async def fetch_required(self, url: str):
        """GET 请求，失败时抛出异常（400/401/403 与长 429 不重试）"""
        max_attempts = max(self._retries, 3)
        retries_left = max_attempts
        while retries_left > 0:
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                text = ""
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        state, wait_sec = self._inspect_response(url, resp)
                        if state in ("not_found", "client_error"):
                            resp.raise_for_status()
                        if state == "ok":
                            text = await resp.text()
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    retries_left -= 1
                    continue
                return json.loads(text)
            except _NonRetryableError:
                raise
            except aiohttp.ClientResponseError as exc:
                if exc.status in (400, 401, 403, 404):
                    raise
                retries_left -= 1
                if retries_left <= 0:
                    raise
                await asyncio.sleep(min(2 ** (max_attempts - retries_left), 5))
            except json.JSONDecodeError as exc:
                log.warning("ESI 响应 JSON 解析失败: %s", url)
                raise aiohttp.ClientError(f"Invalid JSON from {url}") from exc
            except (TimeoutError, aiohttp.ClientError):
                retries_left -= 1
                if retries_left <= 0:
                    raise
                await asyncio.sleep(min(2 ** (max_attempts - retries_left), 5))
        raise aiohttp.ClientError("Rate limit retries exhausted")

    async def post(self, url: str, json: dict | list | None = None):
        """POST JSON 请求，返回解析后的 JSON；404/超时/不可重试错误返回 None。"""
        for attempt in range(self._retries):
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                payload = None
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.post(url, json=json, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        state, wait_sec = self._inspect_response(url, resp)
                        if state == "ok":
                            payload = await resp.json()
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    if attempt + 1 < self._retries:
                        continue
                    return None
                if state in ("not_found", "client_error"):
                    return None
                return payload
            except _NonRetryableError:
                return None
            except (ValueError, aiohttp.ContentTypeError):
                log.warning("ESI POST 响应 JSON 解析失败: %s", url)
                return None
            except (TimeoutError, aiohttp.ClientError):
                if attempt + 1 >= self._retries:
                    return None
                await asyncio.sleep(min(2**attempt, 5))
        return None

    async def get_text(self, url: str) -> str | None:
        """GET 请求，返回原始文本"""
        max_attempts = max(self._retries, 3)
        retries_left = max_attempts
        while retries_left > 0:
            try:
                await self._limiter_for(url).acquire()
                wait_sec = 0.0
                text: str | None = None
                async with self.semaphore:  # type: ignore[union-attr]
                    async with self.session.get(url, timeout=self._timeout) as resp:  # type: ignore[union-attr]
                        state, wait_sec = self._inspect_response(url, resp)
                        if state == "ok":
                            text = await resp.text()
                if wait_sec > 0:
                    await asyncio.sleep(wait_sec)
                if state == "retry":
                    retries_left -= 1
                    continue
                if state in ("not_found", "client_error"):
                    return None
                return text
            except _NonRetryableError:
                return None
            except (TimeoutError, aiohttp.ClientError):
                retries_left -= 1
                if retries_left <= 0:
                    return None
                await asyncio.sleep(min(2 ** (max_attempts - retries_left), 5))
        return None
