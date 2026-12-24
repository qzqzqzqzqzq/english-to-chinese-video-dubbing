"""Shared window chrome, typography and animated controls."""

from PySide6.QtCore import QEasingCurve, QVariantAnimation
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication


def font(px=14, bold=False, mono=False):
    f = QFont()
    if mono:
        f.setFamilies(["Cascadia Mono", "Consolas"])
    elif bold:
        f.setFamilies(["Noto Sans SC Medium", "MiSans", "Microsoft YaHei UI"])
    else:
        f.setFamilies(["Segoe UI Variable Text", "MiSans", "Noto Sans SC", "Microsoft YaHei UI"])
    f.setHintingPreference(QFont.PreferNoHinting)
    f.setPixelSize(px)
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


def setup_fonts():
    app = QApplication.instance()
    if app.property("fontsReady"):
        return
    app.setFont(font())
    app.setProperty("fontsReady", True)


def tween(owner, callback, ms=155):
    anim = QVariantAnimation(owner)
    anim.setDuration(ms)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.valueChanged.connect(callback)
    return anim


def run(anim, start, end):
    anim.stop()
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.start()


def mix(a, b, t):
    x, y = QColor(a), QColor(b)
    return QColor.fromRgbF(*[m + (n - m) * t for m, n in zip(x.getRgbF(), y.getRgbF())])
