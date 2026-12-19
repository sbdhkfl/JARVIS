"""Dark, spacious desktop theme inspired by the APEX visual language."""

from __future__ import annotations

COLORS = {
    "canvas": "#080B12",
    "sidebar": "#0A0F1B",
    "card": "#111827",
    "card_raised": "#151E30",
    "border": "#1C2A42",
    "border_bright": "#28456F",
    "text": "#E8F1FF",
    "muted": "#8AA0BF",
    "dim": "#5E7697",
    "blue": "#168BFF",
    "cyan": "#00D9FF",
    "green": "#2EE6A6",
    "red": "#FF5C7A",
    "amber": "#FFB547",
}

APP_QSS = """
* {
    font-family: "Segoe UI", "Inter", sans-serif;
    outline: none;
}
QMainWindow, QWidget#root {
    background-color: #080B12;
    color: #E8F1FF;
}
QWidget#navRail {
    background-color: #0A0F1B;
    border-right: 1px solid #141F33;
}
QLabel {
    color: #E8F1FF;
    background: transparent;
}
QLabel#brandTitle {
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 3px;
}
QLabel#brandCaption {
    color: #5E7697;
    font-size: 10px;
    letter-spacing: 1px;
}
QLabel#pageTitle {
    font-size: 26px;
    font-weight: 800;
    letter-spacing: 0.4px;
}
QLabel#pageSubtitle, QLabel#muted {
    color: #8AA0BF;
    font-size: 12px;
}
QLabel#sectionLabel {
    color: #5E7697;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.6px;
}
QLabel#heroTitle {
    font-size: 34px;
    font-weight: 800;
    letter-spacing: -0.5px;
}
QLabel#heroSubtitle {
    color: #8AA0BF;
    font-size: 14px;
}
QLabel#brandMark {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #168BFF, stop:1 #00D9FF);
    color: #04111F;
    border-radius: 12px;
    font-size: 22px;
    font-weight: 900;
}
QPushButton {
    background-color: #111827;
    border: 1px solid #22334E;
    border-radius: 10px;
    color: #E8F1FF;
    padding: 9px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton:hover {
    border-color: #168BFF;
    background-color: #142238;
}
QPushButton:pressed {
    background-color: #0F2D4D;
}
QPushButton:disabled {
    color: #5E7697;
    border-color: #18263C;
    background-color: #0E1626;
}
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #168BFF, stop:1 #00B8E6);
    border: 1px solid #168BFF;
    color: #04111F;
    font-weight: 800;
}
QPushButton#primary:hover {
    border-color: #00D9FF;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2A9BFF, stop:1 #1AD0F5);
}
QPushButton#ghost {
    background: transparent;
    border: 1px solid transparent;
    color: #8AA0BF;
}
QPushButton#ghost:hover {
    color: #E8F1FF;
    background-color: #111827;
    border-color: #22334E;
}
QPushButton#danger {
    background: transparent;
    border: 1px solid #4A2534;
    color: #FF7D96;
}
QPushButton#danger:hover {
    border-color: #FF5C7A;
    background-color: #2A121D;
}
QPushButton#navButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    color: #8AA0BF;
    text-align: left;
    padding: 11px 14px;
    font-weight: 600;
    font-size: 13px;
}
QPushButton#navButton:hover {
    background-color: #101A2B;
    color: #E8F1FF;
}
QPushButton#navButton:checked {
    background-color: #10233B;
    border-color: #1B426D;
    color: #E8F1FF;
}
QPushButton#chip {
    background-color: #0D1727;
    border: 1px solid #1E304B;
    color: #B7CBE6;
    border-radius: 16px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#chip:hover {
    border-color: #00D9FF;
    color: #E8F1FF;
}
QFrame#card {
    background-color: #111827;
    border: 1px solid #1C2A42;
    border-radius: 14px;
}
QFrame#card:hover {
    border-color: #28456F;
}
QFrame#heroCard {
    background-color: #0D1525;
    border: 1px solid #17263F;
    border-radius: 18px;
}
QFrame#bubbleUser {
    background-color: #123A63;
    border: 1px solid #1D5A93;
    border-radius: 14px;
}
QFrame#bubbleAssistant {
    background-color: #111827;
    border: 1px solid #1C2A42;
    border-radius: 14px;
}
QFrame#bubbleError {
    background-color: #23121B;
    border: 1px solid #532738;
    border-radius: 14px;
}
QLabel#bubbleText {
    color: #E8F1FF;
    font-size: 13px;
}
QLabel#bubbleMeta {
    color: #6F87A8;
    font-size: 10px;
}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background-color: #0B1322;
    border: 1px solid #1E304B;
    border-radius: 10px;
    color: #E8F1FF;
    padding: 9px 11px;
    selection-background-color: #168BFF;
    selection-color: #04111F;
    font-size: 13px;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #168BFF;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #0F1829;
    border: 1px solid #28456F;
    color: #E8F1FF;
    selection-background-color: #168BFF;
    selection-color: #04111F;
    outline: none;
}
QCheckBox {
    color: #B7CBE6;
    spacing: 8px;
    font-size: 12px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid #2B4263;
    background-color: #0B1322;
}
QCheckBox::indicator:checked {
    background-color: #168BFF;
    border-color: #168BFF;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #233754;
    border-radius: 4px;
    min-height: 26px;
}
QScrollBar::handle:vertical:hover {
    background: #31527C;
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}
QTabWidget::pane {
    border: 1px solid #1C2A42;
    border-radius: 12px;
    background-color: #0D1525;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #8AA0BF;
    border: none;
    padding: 10px 16px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    color: #00D9FF;
    border-bottom: 2px solid #00D9FF;
}
QListWidget {
    background-color: transparent;
    border: none;
    color: #E8F1FF;
    outline: none;
}
QListWidget::item {
    padding: 10px 8px;
    border-radius: 8px;
    color: #B7CBE6;
}
QListWidget::item:hover {
    background-color: #101A2B;
}
QListWidget::item:selected {
    background-color: #10233B;
    color: #E8F1FF;
}
QToolTip {
    background-color: #111827;
    color: #E8F1FF;
    border: 1px solid #28456F;
    padding: 4px;
}
"""
