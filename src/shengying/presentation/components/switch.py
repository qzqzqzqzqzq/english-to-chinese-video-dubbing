from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox

from shengying.presentation.components.theme import font, run, tween


class Switch(QCheckBox):
    def __init__(self, text):
        super().__init__(text)
        self.slide = tween(self, self.moveThumb, 180)
        self.position = 0.0
        self.toggled.connect(lambda checked: run(self.slide, self.position, float(checked)))
        self.setFixedHeight(33)
        self.setCursor(Qt.PointingHandCursor)

    def moveThumb(self, pos):
        self.position = pos
        self.update()

    def sizeHint(self):
        return QSize(240, 33)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(font(14))
            p.setPen(QColor("#f1edfd"))
            p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, self.text())
            x = self.width() - 42
            p.setPen(QPen(QColor("#d4c6fe"), 1) if self.hasFocus() else Qt.NoPen)
            p.setBrush(QColor("#bca3fe" if self.isChecked() else "#46485d"))
            p.drawRoundedRect(QRectF(x, 5, 41, 23), 11.5, 11.5)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#312346" if self.isChecked() else "#eae7f6"))
            p.drawEllipse(QPointF(x + 11.5 + 18 * self.position, 16.5), 8.4, 8.4)
