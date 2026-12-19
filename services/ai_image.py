"""把本地图片压成模型能直接吃下的 data URL（不依赖 Pillow，用 Qt 自带的 QImage）。

参数取自同机问卷系统（SurveyKing）的 AiImageSupport：最长边 1568、透明底铺白、
JPEG 质量 0.82、原文上限 10 MB / 1600 万像素。这些数字不是随便定的 —— 1568 是主流
多模态模型单图的高性价比上限，再大只是烧 token 不涨信息量。
"""

from __future__ import annotations

import base64
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter

__all__ = ["ALLOWED_EXTENSIONS", "MAX_EDGE", "MAX_PIXELS", "MAX_RAW_BYTES", "from_bytes", "from_file"]

MAX_RAW_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_EDGE = 1568
JPEG_QUALITY = 82
ALLOWED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})


def from_bytes(raw: bytes) -> str | None:
    """原始图片字节 → `data:image/jpeg;base64,...`。

    格式不支持、解码失败、超过 10 MB 或超过 1600 万像素时返回 None（调用方给提示，不抛异常）。
    """
    if not raw or len(raw) > MAX_RAW_BYTES:
        return None
    raw_buffer = QBuffer()
    raw_buffer.setData(QByteArray(raw))
    if not raw_buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(raw_buffer)
    header_size = reader.size()
    if header_size.isValid():
        if header_size.width() <= 0 or header_size.height() <= 0:
            return None
        if header_size.width() * header_size.height() > MAX_PIXELS:
            return None
    image = reader.read()
    if image.isNull():
        return None
    if image.width() * image.height() > MAX_PIXELS:
        return None

    # 透明底铺白：JPEG 没有 alpha，直接压会把透明区变黑
    if image.hasAlphaChannel():
        canvas = QImage(image.size(), QImage.Format.Format_RGB32)
        canvas.fill(Qt.GlobalColor.white)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, image)
        painter.end()
        image = canvas

    if max(image.width(), image.height()) > MAX_EDGE:
        image = image.scaled(
            MAX_EDGE,
            MAX_EDGE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, b"JPEG", JPEG_QUALITY):
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buffer.data().data()).decode("ascii")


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
