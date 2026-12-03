"""Theme-aware SVG line icons for the NuCytoSeg desktop shell."""
from functools import lru_cache

from qtpy.QtCore import QByteArray, QRectF, Qt
from qtpy.QtGui import QIcon, QIconEngine, QPainter, QPixmap
from qtpy.QtSvg import QSvgRenderer

from .design_system import current_colors

# All paths use the same 24 × 24 grid, stroke and line endings.
PATHS = {
    "plus": "M12 4v16M4 12h16",
    "undo": "m9 4-5 5 5 5 M4 9h9c5 0 7 4 7 8",
    "redo": "m15 4 5 5-5 5 m5-5h-9c-5 0-7 4-7 8",
    "eye": "M2.5 12c5-9 14-9 19 0-5 9-14 9-19 0z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
    "eye_off": "M2.5 12c5-9 14-9 19 0-5 9-14 9-19 0z M4 4l16 16",
    "folder": "M3 19V6h6l3 3h9l-2 10z",
    "open": "M3 19V6h6l3 3h9l-2 10z M7 14h10m-4-3 4 3-4 3",
    "sliders": "M3 6h5m4 0h9 M3 12h11m4 0h3 M3 18h7m4 0h7 M8 4v4m6 2v4m-4 2v4",
    "segment": "M3 7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z M11 9a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z M18 15a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z",
    "review": "m4 17 11-11 3 3L7 20H4z m11 1 2 2 5-6",
    "link": "m10 14 4-4 m-1-2 2-2a3.5 3.5 0 0 1 5 5l-3 3a3.5 3.5 0 0 1-5 0 m-1 2-2 2a3.5 3.5 0 0 1-5-5l3-3a3.5 3.5 0 0 1 5 0",
    "bars": "M3 21h18 M5 20v-7h3v7m3 0V9h3v11m3 0V4h3v16",
    "quality": "M3 20h18 M3 16l5-5 4 3 5-8 4 2",
    "export": "M17 13v7H4V7h7 M12 12l9-9m-6 0h6v6",
    "view2d": "M4 5h16v14H4z M7 15l5-5 5 6",
    "view3d": "m12 3 9 5v9l-9 5-9-5V8z m-9 5 9 5 9-5 m-9 5v9",
    "pan": "M12 3v18M3 12h18 M9 6l3-3 3 3 M9 18l3 3 3-3 M6 9l-3 3 3 3m12-6 3 3-3 3",
    "select": "M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M12 2v6m0 8v6M2 12h6m8 0h6",
    "pick": "M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M12 2v6m0 8v6M2 12h6m8 0h6m-10 0h.01",
    "paint": "m5 17 11-11 3 3L8 20H4z m9-9 3 3",
    "erase": "m4 16 9-11 8 7-8 8H8z m4-5 6 5m-4 4h9",
    "fit": "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
    "focus": "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5m-8-8h.01",
    "collapse": "m15 5-7 7 7 7",
    "expand": "m9 5 7 7-7 7",
    "chevron_down": "m5 8 7 7 7-7",
    "close": "M5 5h14v14H5z m4 4 6 6m0-6-6 6",
    "restore": "M4 12a8 8 0 1 1 3 6 M4 6v6h6",
    "reset": "M4 12a8 8 0 1 1 3 6 M4 6v6h6m2-4v5",
    "image": "M3 4h18v16H3z m1 14 6-6 4 4 3-3 4 5 M8 8h.01",
    "labels": "M11 9a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M21 15a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
    "help": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z M9 9a3 3 0 1 1 5 2c-2 1-2 2-2 3m0 3h.01",
    "check": "m4 12 5 5L20 6",
    "warning": "M12 3 2 21h20z m0 7v4m0 3h.01",
    "other": "M4 4h16v16H4z m4 8h8",
}
CATEGORIES = {
    **dict.fromkeys(("eye", "eye_off", "image", "view2d", "view3d", "pan", "fit", "help"), "information"),
    "sliders": "accent",
    **dict.fromkeys(("review", "select", "pick", "paint", "erase", "focus"), "highlight"),
    **dict.fromkeys(("segment", "labels", "link"), "analysis"),
    **dict.fromkeys(("bars", "quality", "check"), "success"),
    "close": "destructive",
    "warning": "warning",
}


@lru_cache(maxsize=256)
def renderer(name, color):
    return QSvgRenderer(QByteArray(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" stroke="{color}" stroke-width="1.8" fill="none" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'.encode()
    ))


class IconEngine(QIconEngine):
    def __init__(self, name, tone):
        super().__init__()
        self.name = name
        self.tone = tone

    def clone(self):
        return IconEngine(self.name, self.tone)

    def scaledPixmap(self, size, mode, state, scale):
        pixmap = self.pixmap(size * scale, mode, state)
        pixmap.setDevicePixelRatio(scale)
        return pixmap

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap

    def paint(self, painter, rect, mode, state):
        colors = current_colors()
        tone = "disabled" if mode == QIcon.Mode.Disabled else self.tone
        side = min(rect.width(), rect.height())
        renderer(self.name, getattr(colors, tone)).render(
            painter, QRectF(rect.x() + (rect.width() - side) / 2,
                            rect.y() + (rect.height() - side) / 2, side, side))


def icon(name, *, accent=False, tone=None):
    return QIcon(IconEngine(name if name in PATHS else "other",
                            tone or ("accent" if accent else CATEGORIES.get(name, "neutral"))))
