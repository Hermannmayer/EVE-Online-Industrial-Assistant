"""FastAPI 极薄后端入口包（方案 B：直接复用零 Qt 依赖的 `services/` 层）。"""

from api.app import create_app

__all__ = ["create_app"]
