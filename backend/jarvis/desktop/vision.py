"""Screen capture helpers for vision-capable models."""

from __future__ import annotations

import base64


def capture_screen_jpeg(max_width: int = 1440, quality: int = 72) -> dict[str, str]:
    """Grab the primary screen as a base64 JPEG attachment (never written to disk)."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    if screen is None:
        raise RuntimeError("No display is available for screen capture.")
    pixmap = screen.grabWindow(0)
    if pixmap.isNull():
        raise RuntimeError("Screen capture returned an empty image.")
    if pixmap.width() > max_width:
        pixmap = pixmap.scaledToWidth(
            max_width,
            Qt.TransformationMode.SmoothTransformation,
        )
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not pixmap.save(buffer, "JPG", quality):
        raise RuntimeError("Could not encode the screen capture.")
    encoded = base64.b64encode(bytes(buffer.data())).decode("ascii")  # type: ignore[call-overload]
    return {"mime_type": "image/jpeg", "data": encoded}
