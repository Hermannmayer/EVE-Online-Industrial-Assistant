"""合同与贸易路由的事件发布代理，保证包级 `publish_event` 可被测试替换。"""

from __future__ import annotations

import sys
from typing import Any


def publish_event(event_name: str, payload: dict[str, Any] | None = None) -> None:
    """将事件转发到包聚合模块当前的 `publish_event`，保留模块级符号替换语义。"""
    package = sys.modules[__package__]
    package.publish_event(event_name, payload)
