"""Look of the Starwork window: Starlight's colours, fonts, icons and small widgets."""

from pathlib import Path
import sys

from PySide6.QtCore import (
    Property,
    QByteArray,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

HERE = Path(__file__).parent

# The dark tokens of css/theme.css.
BG, SIDE, CARD, RAISED = "#0a1020", "#0d1528", "#111b30", "#18243c"
LINE, LINE_STRONG = "#22304a", "#3a4b62"
INK, MUTED, FAINT = "#e9eff9", "#a7b4c8", "#8593a8"
ACCENT, PRIMARY, PRIMARY_INK = "#9db8e8", "#c9d9f1", "#101a2c"
GOOD, WARN, BAD = "#8fd0a8", "#e6c384", "#f0a0a8"

STAR = (
    "M12 .587l3.668 7.431 8.2 1.192-5.934 5.786 1.401 8.168L12 19.771"
    "l-7.335 3.393 1.401-8.168L.132 9.21l8.2-1.192z"
)
ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "changes": '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M12 10v6M9 18h6"/>',
    "terminal": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>',
    "workflows": '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.5 6H15a3 3 0 0 1 0 6H9a3 3 0 0 0 0 6h6.5"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "play": '<path d="M7 4.5v15l12-7.5z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "screen": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    "undo": '<path d="M4 9h10a5 5 0 0 1 0 10h-3M4 9l4-4M4 9l4 4"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
}


def svg_pixmap(body, color, size, scale=3, filled=False, gap=0):
    paint = (
        f'fill="{color}"'
        if filled
        else f'fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"'
    )
    source = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" {paint}>{body}</svg>'
    pixmap = QPixmap(QSize(size + gap, size) * scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(source.encode())).render(
        painter, QRectF(0, 0, size * scale, size * scale)
    )
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def icon(name, color=MUTED, active=None, size=18):
    """An icon with some space before the text that follows it."""
    result = QIcon(svg_pixmap(ICONS[name], color, size, gap=5))
    if active:
        result.addPixmap(
            svg_pixmap(ICONS[name], active, size, gap=5), QIcon.Normal, QIcon.On
        )
    return result


def star(size, color=ACCENT):
    return svg_pixmap(f'<path d="{STAR}"/>', color, size, filled=True)


STYLE = f"""
* {{ font-family: "Instrument Sans", "Segoe UI"; font-size: 14px; color: {INK}; outline: 0; }}
#window, #page, QScrollArea, #scroll {{ background: {BG}; border: 0; }}
QDialog {{ background: {CARD}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-family: "Instrument Serif", Georgia; font-size: 32px; }}
QLabel[role="heading"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="small"] {{ color: {FAINT}; font-size: 13px; }}
QLabel[role="error"] {{ color: {BAD}; font-size: 13px; }}
QLabel[role="pill"] {{ color: {ACCENT}; background: {RAISED}; border: 1px solid {LINE}; border-radius: 12px; padding: 3px 11px; font-size: 13px; font-weight: 500; }}
QLabel[role="code"] {{ background: {BG}; border: 1px solid {LINE_STRONG}; border-radius: 10px; padding: 14px; font-family: "Cascadia Mono", Consolas; font-size: 20px; letter-spacing: 1px; }}
QLabel[role="step"] {{ color: {ACCENT}; background: {RAISED}; border-radius: 11px; font-size: 12px; font-weight: 600; }}
#sidebar {{ background: {SIDE}; border: 0; border-right: 1px solid {LINE}; }}
#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
#notice {{ background: #2a2618; border: 1px solid #5c4f2c; border-radius: 12px; }}
#row {{ background: transparent; border: 0; border-bottom: 1px solid {LINE}; }}
#row[last="true"] {{ border-bottom: 0; }}
QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 10px; padding: 9px 16px; font-weight: 500; }}
QPushButton:hover {{ background: #202e4a; border-color: {LINE_STRONG}; }}
QPushButton:pressed {{ background: #1b2740; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #5b6981; background: {CARD}; border-color: {LINE}; }}
QPushButton[kind="primary"] {{ background: {PRIMARY}; color: {PRIMARY_INK}; border-color: {PRIMARY}; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: #dceafc; }}
QPushButton[kind="primary"]:focus {{ border: 2px solid {ACCENT}; padding: 8px 15px; }}
QPushButton[kind="primary"]:disabled {{ background: #2b3a55; color: #8c9ab0; border-color: #2b3a55; }}
QPushButton[kind="danger"] {{ color: {BAD}; border-color: #5a3541; background: #241a29; }}
QPushButton[kind="danger"]:hover {{ background: #33212f; border-color: #80495a; }}
QPushButton[kind="danger"]:disabled {{ color: #6d5560; border-color: {LINE}; background: {CARD}; }}
QPushButton[kind="link"] {{ background: transparent; border: 1px solid transparent; color: {ACCENT}; padding: 6px 8px; }}
QPushButton[kind="link"]:hover {{ color: {INK}; }}
QPushButton[kind="link"]:focus {{ border-color: {LINE_STRONG}; }}
QPushButton[kind="nav"] {{ background: transparent; border: 1px solid transparent; color: {MUTED}; text-align: left; padding: 9px 12px; }}
QPushButton[kind="nav"]:hover {{ background: {CARD}; color: {INK}; }}
QPushButton[kind="nav"]:checked {{ background: {RAISED}; color: {INK}; }}
QPushButton[kind="nav"]:focus {{ border-color: {LINE_STRONG}; }}
QLineEdit {{ background: {BG}; border: 1px solid {LINE_STRONG}; border-radius: 10px; padding: 11px 14px; selection-background-color: #34507f; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit#code {{ font-family: "Cascadia Mono", Consolas; font-size: 18px; letter-spacing: 1px; }}
QPlainTextEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; padding: 12px; font-family: "Cascadia Mono", Consolas; font-size: 13px; selection-background-color: #34507f; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2b3a55; border-radius: 3px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {LINE_STRONG}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2b3a55; border-radius: 3px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; width: 0; height: 0; }}
QToolTip {{ background: {RAISED}; color: {INK}; border: 1px solid {LINE_STRONG}; padding: 5px; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE_STRONG}; padding: 5px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {RAISED}; }}
"""


def apply(app):
    for path in (HERE / "assets" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(path))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)


def dark_frame(window):
    """Give the system title bar the window's colour (ignored before Windows 11)."""
    if sys.platform != "win32":
        return
    import ctypes

    for key, value in ((20, 1), (35, 0x281510), (36, 0xF9EFE9)):
        number = ctypes.c_int(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(window.winId())), key, ctypes.byref(number), 4
        )


def label(text="", role="", wrap=False):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setProperty("role", role)
    item.setWordWrap(wrap)
    return item


def button(text, action, kind="", icon_name=""):
    item = QPushButton(text)
    item.setCursor(Qt.PointingHandCursor)
    item.setProperty("kind", kind)
    if icon_name:
        color = {"primary": PRIMARY_INK, "danger": BAD, "link": ACCENT}.get(kind, MUTED)
        item.setIcon(icon(icon_name, color, INK if kind == "nav" else None))
        item.setIconSize(QSize(23, 18))
    item.clicked.connect(lambda *_: action())
    return item


def card(margins=(20, 18, 20, 18), spacing=10, name="card"):
    frame = QFrame()
    frame.setObjectName(name)
    box = QVBoxLayout(frame)
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return frame, box


def line(*items, spacing=10):
    """A row of widgets. None is the flexible gap."""
    box = QHBoxLayout()
    box.setSpacing(spacing)
    for item in items:
        if item is None:
            box.addStretch(1)
        elif hasattr(item, "addWidget"):
            box.addLayout(item)
        else:
            box.addWidget(item)
    return box


class Dot(QLabel):
    def __init__(self, size=9):
        super().__init__()
        self.setFixedSize(size, size)
        self.color("#5b6981")

    def color(self, value):
        self.setStyleSheet(
            f"background: {value}; border-radius: {self.width() // 2}px;"
        )


class Switch(QAbstractButton):
    """An on/off switch that also works with Tab and Space."""

    def __init__(self, checked, name):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(44, 26)
        self._at = float(checked)
        self.move_knob = QPropertyAnimation(self, b"at", self)
        self.move_knob.setDuration(130)
        self.move_knob.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self.slide)

    def slide(self, on):
        self.move_knob.stop()
        self.move_knob.setEndValue(float(on))
        self.move_knob.start()

    def get_at(self):
        return self._at

    def set_at(self, value):
        self._at = value
        self.update()

    at = Property(float, get_at, set_at)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(ACCENT) if self.hasFocus() else Qt.NoPen)
        painter.setBrush(QColor(PRIMARY if self.isChecked() else "#2b3a55"))
        painter.drawRoundedRect(QRectF(1, 1, 42, 24), 12, 12)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(PRIMARY_INK if self.isChecked() else MUTED))
        painter.drawEllipse(QRectF(5 + self._at * 18, 5, 16, 16))


class Ask(QDialog):
    """A question in the window's own look. The safe answer has the focus."""

    def __init__(self, parent, title, text, yes="", no="Cancel", danger=False, field=None, code=""):
        super().__init__(parent)
        self.setWindowTitle("Starwork")
        self.setFixedWidth(470)
        box = QVBoxLayout(self)
        box.setContentsMargins(26, 24, 26, 22)
        box.setSpacing(12)
        box.addWidget(label(title, "heading", True))
        body = label(text, "muted", True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(body)
        if code:
            shown = label(code, "code")
            shown.setAlignment(Qt.AlignCenter)
            box.addWidget(shown)
        self.field = field
        if field:
            box.addWidget(field)
        box.addSpacing(6)
        cancel = button(no, self.reject)
        row = line(None, cancel)
        if yes:
            row.addWidget(button(yes, self.accept, "danger" if danger else "primary"))
        box.addLayout(row)
        (field or cancel).setFocus()
        dark_frame(self)


def ask(parent, title, text, yes, **options):
    return Ask(parent, title, text, yes, **options).exec() == QDialog.Accepted


def tell(parent, title, text):
    Ask(parent, title, text, no="OK").exec()


class Elided(QLabel):
    """One line that shortens in the middle instead of widening the window."""

    def __init__(self, text="", role=""):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setProperty("role", role)
        self.setMinimumWidth(40)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.setFont(self.font())
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width())
        painter.drawText(self.rect(), int(self.alignment() | Qt.AlignVCenter), text)
