from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

paths = {
    "logo": "M2 10v4 M7 5v14 M12 8v8 M17 3v18 M22 10v4",
    "play": "M7 4L20 12L7 20Z",
    "pause": "M7 5h3v14H7z M14 5h3v14h-3z",
    "back": "M11 6L5 12l6 6 M19 6l-6 6 6 6",
    "next": "M5 6l6 6-6 6 M13 6l6 6-6 6",
    "volume": "M3 9h4l5-4v14l-5-4H3z M16 8q4 4 0 8 M19 5q7 7 0 14",
    "mute": "M3 9h4l5-4v14l-5-4H3z M16 9l6 6m-6 0l6-6",
    "open": "M3 18V5h7l2 3h9v3 M3 19l3-8h16l-3 8z",
    "add": "M12 4v16M4 12h16",
    "minus": "M4 12h16",
    "zoomIn": "M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M7 10.5h7M10.5 7v7",
    "zoomOut": "M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M7 10.5h7",
    "srt": "M3 5h18v14H3zM6 12h3m3 0h6M6 15h7m3 0h2",
    "export": "M4 14v6h16v-6M12 3v12M7 10l5 5 5-5",
    "settings": "M4 6h7m4 0h5M4 12h2m4 0h10M4 18h10m4 0h2M11 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M6 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M14 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "in": "M10 4H5v16h5 M20 12H9m5-5-5 5 5 5",
    "out": "M14 4h5v16h-5M4 12h11m-5-5 5 5-5 5",
    "fit": "M3 4v16m18-16v16M7 12h10m-3-3 3 3-3 3m-4-6-3 3 3 3",
    "preview": "M3.5 5v14M20.5 5v14M9 6.5l8 5.5-8 5.5Z",
    "expand": "M4 9V4h5M15 4h5v5M4 15v5h5m6 0h5v-5",
    "clip": "M4 5h16v14H4z M10 9l5 3-5 3Z",
    "loop": "M5 12V8a2 2 0 0 1 2-2h12l-3-3m0 6 3-3M19 12v4a2 2 0 0 1-2 2H5l3 3m0-6-3 3",
}


def icon(k, col="#c7c8d9"):
    fill = col if k in ("play", "pause") else "none"
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path stroke="{col}" fill="{fill}" stroke-linejoin="round" stroke-linecap="round" stroke-width="{2.6 if k == "logo" else 1.7}" d="{paths[k]}"/></svg>'
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    q = QPainter(pix)
    QSvgRenderer(svg.encode()).render(q)
    q.end()
    return QIcon(pix)
