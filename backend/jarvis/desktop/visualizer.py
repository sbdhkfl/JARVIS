"""Animated geometric core visualizer for the desktop Home page."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget


class CoreVisualizer(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 320)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self.state = "idle"
        self._phase = 0.0
        self._pulse = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(360, 360)

    def _tick(self) -> None:
        speed = 0.018 if self.state == "thinking" else 0.006
        self._phase = (self._phase + speed) % (2 * math.pi)
        self._pulse = (self._pulse + (0.055 if self.state == "thinking" else 0.022)) % (
            2 * math.pi
        )
        self.update()

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()
        height = self.height()
        cx = width / 2
        cy = height / 2
        base = min(width, height) * 0.36
        active = self.state == "thinking"
        accent = QColor("#00D9FF") if active else QColor("#168BFF")
        cyan = QColor("#00D9FF")

        # Ambient glow.
        glow = QRadialGradient(QPointF(cx, cy), base * 1.55)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 78 if active else 46))
        glow.setColorAt(0.55, QColor(22, 139, 255, 18 if active else 10))
        glow.setColorAt(1.0, QColor(8, 11, 18, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), base * 1.55, base * 1.55)

        # Outer orbit rings.
        for index, radius in enumerate((base * 0.95, base * 1.18, base * 1.42)):
            alpha = (64, 36, 20)[index]
            pen = QPen(QColor(68, 128, 200, alpha), 1.0 if index else 1.4)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Rotating arcs.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, (radius, span, offset, color) in enumerate(
            (
                (base * 0.95, 88, 1.0, accent),
                (base * 1.18, 56, -1.4, cyan),
                (base * 1.42, 34, 2.1, QColor("#6FA8FF")),
            )
        ):
            angle = math.degrees(self._phase * offset) + (index * 55)
            pen = QPen(color, 2.2 if index == 0 else 1.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
            painter.drawArc(rect, int(angle * 16), int(span * 16))

        # Breathing inner ring.
        pulse_radius = base * (0.56 + 0.035 * math.sin(self._pulse))
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 125), 1.6))
        painter.drawEllipse(QPointF(cx, cy), pulse_radius, pulse_radius)

        # Orbiting nodes.
        for index in range(3):
            angle = self._phase * (1.6 if active else 1.0) + index * (2 * math.pi / 3)
            radius = base * 1.18
            px = cx + math.cos(angle) * radius
            py = cy + math.sin(angle) * radius
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#00D9FF") if index == 0 else QColor("#168BFF"))
            painter.drawEllipse(QPointF(px, py), 3.5, 3.5)

        # Core diamond.
        core = base * 0.43
        diamond = QRectF(cx - core, cy - core, core * 2, core * 2)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(45 + math.degrees(math.sin(self._pulse) * 0.04))
        gradient = QLinearGradient(-core, -core, core, core)
        gradient.setColorAt(0.0, QColor("#1A2A45"))
        gradient.setColorAt(0.55, QColor("#11243D"))
        gradient.setColorAt(1.0, QColor("#0B5C97") if active else QColor("#102A49"))
        painter.setPen(QPen(accent, 1.6))
        painter.setBrush(gradient)
        painter.drawRoundedRect(diamond, 22, 22)
        painter.restore()

        # Center mark.
        painter.setPen(QColor("#E8F1FF"))
        font = QFont("Segoe UI", 26, QFont.Weight.Black)
        painter.setFont(font)
        painter.drawText(diamond, Qt.AlignmentFlag.AlignCenter, "J")

        # State label below.
        caption = "PROCESSING" if active else "CORE ONLINE"
        painter.setPen(QColor("#5E7697") if not active else QColor("#00D9FF"))
        caption_font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        caption_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
        painter.setFont(caption_font)
        label_rect = QRectF(cx - 120, cy + base * 1.5, 240, 26)
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, caption)

        painter.end()
