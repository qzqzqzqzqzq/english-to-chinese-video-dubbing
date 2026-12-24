"""Compact export sheet, with one selection per file type."""

from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel

from shengying.domain.assets import NAMES
from shengying.domain.layout import Layout
from shengying.infrastructure.media.captions import read_cues
from shengying.presentation.components.buttons import Button, Segments
from shengying.presentation.components.sheets import Sheet, notify
from shengying.presentation.components.theme import font, mix, run, tween
from shengying.presentation.dialogs.captions import CaptionSheet
from shengying.presentation.i18n import ui_text


class ExportChoice(QCheckBox):
    def __init__(self, title, format_name, icon, detail=""):
        super().__init__(title)
        self.format_name = format_name
        self.symbol = icon
        self.detail = detail
        self.setAccessibleName(title + " " + format_name + " " + detail)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(74 if detail else 54)
        self.level = 0.0
        self.animation = tween(self, self.shift)
        self.toggled.connect(lambda on: run(self.animation, self.level, float(on)))

    def shift(self, value):
        self.level = value
        self.update()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        hot = self.underMouse() or self.hasFocus()
        q.setBrush(mix("#2e3140" if hot else "#232530", "#352d50", self.level))
        q.setPen(QPen(mix("#77758c" if hot else "#373948", "#b69cff", self.level), 1.1))
        q.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        center = self.height() // 2
        self.symbol.paint(q, 46, center - 10, 20, 20)
        x, y = 16, center - 8
        q.setBrush(mix("#181a24", "#c7b1ff", self.level))
        q.setPen(QPen(mix("#686b80", "#c7b1ff", self.level), 1))
        q.drawRoundedRect(QRectF(x, y, 16, 16), 5, 5)
        if self.isChecked():
            q.setPen(QPen(QColor("#2b1c4c"), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            q.drawPolyline([QPointF(x + 4, y + 8), QPointF(x + 7, y + 11), QPointF(x + 12, y + 5)])
        q.setFont(font(15, True))
        q.setPen(QColor("#f0eefb"))
        baseline = 30 if self.detail else center + 5
        q.drawText(77, baseline, self.text())
        end = 77 + q.fontMetrics().horizontalAdvance(self.text())
        q.setFont(font(12, mono=True))
        q.setPen(QColor("#bcb4db"))
        q.drawText(end + 10, baseline, self.format_name)
        if self.detail:
            q.setFont(font(13))
            q.setPen(QColor("#bdb8cf"))
            q.drawText(77, 52, self.detail)
        q.end()


class ExportSheet(Sheet):
    def __init__(self, parent, directory, mode, place, icon, layout=None):
        super().__init__(parent)
        self.setFixedWidth(512)
        self.title(ui_text("action.export"))
        self.v.setSpacing(8)
        self.mode, self.place = mode, place
        self.captionLayout = layout
        self.video = ExportChoice(
            ui_text("export.video"), "MP4", icon("clip", "#cdbbff"), self.description()
        )
        videoRow = QHBoxLayout(self.video)
        videoRow.setContentsMargins(0, 0, 10, 0)
        videoRow.addStretch()
        self.layoutButton = Button(ui_text("export.edit"))
        self.layoutButton.setFixedHeight(34)
        self.layoutButton.setToolTip("调整画面大小和位置" if mode == 2 else "独立移动和缩放画面、字幕")
        self.layoutButton.clicked.connect(self.editLayout)
        videoRow.addWidget(self.layoutButton)
        self.v.addWidget(self.video)
        separate = QLabel(ui_text("export.separate"))
        separate.setStyleSheet("color:#c3c5d5;font-size:13px;margin-top:6px;margin-bottom:1px")
        self.v.addWidget(separate)
        self.audio = ExportChoice(ui_text("export.audio"), "WAV", icon("logo", "#cdbbff"))
        self.subs = ExportChoice(ui_text("export.subtitles"), "SRT", icon("srt", "#cdbbff"))
        self.v.addWidget(self.audio)
        self.v.addWidget(self.subs)
        switch = QHBoxLayout(self.subs)
        switch.setContentsMargins(0, 0, 9, 0)
        switch.addStretch()
        self.language = Segments(
            [ui_text("captions.chinese"), ui_text("captions.bilingual")],
            lambda _: self.subs.setChecked(True),
        )
        self.language.setFixedWidth(142)
        switch.addWidget(self.language)
        location = QHBoxLayout()
        location.setSpacing(8)
        location.setContentsMargins(1, 6, 1, 6)
        self.v.addLayout(location)
        location.addWidget(QLabel(ui_text("export.save_to")))
        self.path = QLabel()
        self.path.setTextFormat(Qt.PlainText)
        self.path.setStyleSheet("color:#b8bbcf;font-size:13px")
        location.addWidget(self.path, 1)
        self.change = Button(ui_text("export.change"))
        self.change.setFixedHeight(32)
        self.change.clicked.connect(self.browse)
        location.addWidget(self.change)
        self.setDirectory(directory)
        actions = QHBoxLayout()
        actions.setSpacing(9)
        self.v.addLayout(actions)
        actions.addStretch()
        cancel = Button(ui_text("action.cancel"))
        cancel.setFixedHeight(40)
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.ok = Button(ui_text("action.export"), "save")
        self.ok.setMinimumWidth(100)
        self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True)
        actions.addWidget(self.ok)
        for choice in (self.video, self.audio, self.subs):
            choice.toggled.connect(self.updateSelection)
        self.video.setChecked(True)

    def description(self):
        text = (
            "中文配音  ·  "
            + [ui_text("captions.zh"), ui_text("captions.both"), ui_text("captions.none")][self.mode]
        )
        if self.captionLayout and self.captionLayout != Layout.preset(self.mode, self.place):
            return text + "  ·  自定义"
        if self.mode == 2:
            return text
        return text + "  ·  " + [ui_text("captions.bottom"), ui_text("captions.top")][self.place]

    def editLayout(self):
        studio = self.parentWidget()
        try:
            cues = (
                []
                if self.mode == 2
                else read_cues(studio.projectDir / (NAMES["both"] if self.mode else NAMES["zh"]))
            )
        except (OSError, ValueError):
            notify(self, "无法预览字幕", "请检查当前项目的字幕文件。")
            return
        start = studio.wave.a
        dlg = CaptionSheet(
            self,
            studio.src,
            cues,
            start,
            studio.playback.absolute() - start,
            self.mode,
            self.place,
            self.captionLayout,
            studio.wave.part,
            studio.wave.b - start,
        )
        if dlg.exec():
            # Explicitly applying the preview also applies its renderer at preset coordinates.
            self.captionLayout = dlg.value
            self.video.detail = self.description()
            self.video.setAccessibleName("合成视频 MP4 " + self.video.detail)
            self.video.update()
        dlg.deleteLater()

    def layoutOptions(self):
        if self.video.isChecked() and self.captionLayout:
            return asdict(self.captionLayout)
        return None

    def setDirectory(self, path):
        self.directory = Path(path)
        self.path.setToolTip(str(self.directory))
        self.path.setText(self.path.fontMetrics().elidedText(str(self.directory), Qt.ElideMiddle, 272))

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, ui_text("export.destination"), str(self.directory))
        if path:
            self.setDirectory(path)

    def items(self):
        items = []
        if self.video.isChecked():
            items.append("video")
        if self.audio.isChecked():
            items.append("audio")
        if self.subs.isChecked():
            items.append(["zh", "both"][self.language.g.checkedId()])
        return items

    def updateSelection(self):
        self.layoutButton.setVisible(self.video.isChecked())
        count = len(self.items())
        self.ok.setEnabled(bool(count))
        self.ok.setText(f"导出 {count} 项" if count > 1 else ui_text("action.export"))
