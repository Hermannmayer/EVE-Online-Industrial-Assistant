"""基于 Qt `QImage` 的图片缩略与 JPEG 编码器，供 `services.ai_image` 注入使用。"""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter

from services.ai_image import MAX_PIXELS, register_image_encoder

_installed = False


def encode_to_jpeg(raw: bytes, max_edge: int, quality: int) -> bytes | None:
    """将原始图片字节解码、透明铺白、等比缩放并压缩为 JPEG 字节；失败返回 None。"""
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

    if image.hasAlphaChannel():
        canvas = QImage(image.size(), QImage.Format.Format_RGB32)
        canvas.fill(Qt.GlobalColor.white)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, image)
        painter.end()
        image = canvas

    if max(image.width(), image.height()) > max_edge:
        image = image.scaled(
            max_edge,
            max_edge,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    out_buffer = QBuffer()
    out_buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(out_buffer, b"JPEG", quality):
        return None
    return bytes(out_buffer.data().data())


def install_qt_image_encoder() -> None:
    """幂等注册 Qt JPEG 编码器到 `services.ai_image`。"""
    global _installed
    if _installed:
        return
    register_image_encoder(encode_to_jpeg)
    _installed = True
