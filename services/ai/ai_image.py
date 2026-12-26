"""把本地图片校验并编码成模型可用的 data URL（编码器由界面层注册，服务层零 Qt 依赖）。"""

from __future__ import annotations

import base64
import os
import struct
from collections.abc import Callable

__all__ = [
    "ALLOWED_EXTENSIONS",
    "JPEG_QUALITY",
    "MAX_EDGE",
    "MAX_PIXELS",
    "MAX_RAW_BYTES",
    "from_bytes",
    "from_file",
    "register_image_encoder",
]

MAX_RAW_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_EDGE = 1568
JPEG_QUALITY = 82
ALLOWED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})

ImageEncoder = Callable[[bytes, int, int], bytes | None]
_encoder: ImageEncoder | None = None

_JPEG_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def register_image_encoder(encoder: ImageEncoder) -> None:
    """注册 JPEG 缩略编码回调：参数 `(raw, max_edge, quality)`，返回 JPEG 字节或 None。"""
    global _encoder
    _encoder = encoder


def _probe_image_dimensions(raw: bytes) -> tuple[int, int] | None:
    """解析 PNG/GIF/JPEG/WEBP 文件头尺寸 `(width, height)`；未知或损坏格式返回 None。"""
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24 and raw[12:16] == b"IHDR":
        width, height = struct.unpack(">II", raw[16:24])
        return int(width), int(height)

    if raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
        width, height = struct.unpack("<HH", raw[6:10])
        return int(width), int(height)

    if raw.startswith(b"\xff\xd8"):
        pos = 2
        total = len(raw)
        while pos + 4 <= total:
            while pos < total and raw[pos] == 0xFF:
                pos += 1
            if pos >= total:
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if pos + 2 > total:
                break
            seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
            if seg_len < 2 or pos + seg_len > total:
                break
            if marker in _JPEG_SOF_MARKERS and seg_len >= 7:
                height, width = struct.unpack(">HH", raw[pos + 3 : pos + 7])
                return int(width), int(height)
            pos += seg_len
        return None

    if len(raw) >= 30 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        chunk = raw[12:16]
        if chunk == b"VP8X" and len(raw) >= 30:
            width = 1 + int.from_bytes(raw[24:27], "little")
            height = 1 + int.from_bytes(raw[27:30], "little")
            return width, height
        if chunk == b"VP8 " and len(raw) >= 30:
            width = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
            return int(width), int(height)
        if chunk == b"VP8L" and len(raw) >= 25:
            bits = struct.unpack("<I", raw[21:25])[0]
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return int(width), int(height)
    return None


def from_bytes(raw: bytes) -> str | None:
    """原始图片字节 → `data:image/jpeg;base64,...`。

    格式不支持、尺寸超限（>1600 万像素）、体积超限（>10 MB）或未注册编码器时返回 None。
    """
    if not raw or len(raw) > MAX_RAW_BYTES:
        return None
    dims = _probe_image_dimensions(raw)
    if dims is None:
        return None
    width, height = dims
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        return None
    if _encoder is None:
        return None
    jpeg_bytes = _encoder(raw, MAX_EDGE, JPEG_QUALITY)
    if not jpeg_bytes:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode("ascii")


def from_file(path: str) -> str | None:
    """读文件并转成 data URL；扩展名不合法、体积超限或解码失败时返回 None。"""
    if not path:
        return None
    if os.path.splitext(path)[1].lower() not in ALLOWED_EXTENSIONS:
        return None
    try:
        size = os.path.getsize(path)
        if size <= 0 or size > MAX_RAW_BYTES:
            return None
        with open(path, "rb") as handle:
            raw = handle.read(MAX_RAW_BYTES + 1)
        if len(raw) > MAX_RAW_BYTES:
            return None
        return from_bytes(raw)
    except OSError:
        return None
