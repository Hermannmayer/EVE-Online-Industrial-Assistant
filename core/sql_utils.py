"""SQL 查询分块与占位符公共工具，防止 SQLite IN 参数超限。"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

SQLITE_IN_CHUNK = 450


def chunked[T](items: Iterable[T], size: int = SQLITE_IN_CHUNK) -> Iterator[list[T]]:
    """将可迭代对象按指定大小分块产出列表。"""
    if size <= 0:
        raise ValueError(f"chunk size must be positive, got {size}")
    batch: list[T] = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def in_placeholders(n: int) -> str:
    """生成 n 个逗号分隔的 SQLite 参数占位符 '?'。"""
    if n <= 0:
        return ""
    return ",".join("?" * n)
