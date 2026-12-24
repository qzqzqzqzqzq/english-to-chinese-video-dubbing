"""Global video and caption transforms, with a time-based source preview."""

from bisect import bisect_right
from dataclasses import replace
from math import hypot

from PySide6.QtCore import QPointF, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QSizePolicy, QSlider, QWidget

from shengying.domain.layout import Layout, clamp
from shengying.infrastructure.media.captions import render_caption, still_args
from shengying.infrastructure.media.ffmpeg import ff
from shengying.presentation.components.buttons import Button, Segments
from shengying.presentation.components.sheets import Sheet
from shengying.presentation.components.theme import font
from shengying.presentation.i18n import ui_text


class Track(QSlider):
    """The thumb follows the pointer, including clicks outside the thumb."""

    def __init__(self, name, timeline=False):
        super().__init__(Qt.Horizontal)
        self.setAccessibleName(name)
        self.setFixedHeight(30)
        self.setCursor(Qt.PointingHandCursor)
        self.timeline = timeline
        self.offset = 0
        self.setMouseTracking(True)
        self.hover = None
        self.setFocusPolicy(Qt.StrongFocus)

    def at(self, x):
        t = clamp((x - 8) / max(1, self.width() - 16), 0, 1)
        return round(self.minimum() + t * (self.maximum() - self.minimum()))

    def thumb(self):
        return 8 + (self.width() - 16) * (self.value() - self.minimum()) / max(
            1, self.maximum() - self.minimum()
        )

    def paintEvent(self, e):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            x = self.thumb()
            y = self.height() / 2
            color = QColor("#bba0ff" if not self.timeline else "#8ce4d4")
            if not self.isEnabled():
                color = QColor("#535467")
            for end, ink in ((self.width() - 8, QColor("#414453")), (x, color)):
                p.setPen(QPen(ink, 4, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(8, y), QPointF(end, y))
            p.setPen(Qt.NoPen)
            if self.hover is not None and not self.isSliderDown():
                p.setBrush(QColor(255, 255, 255, 130))
                p.drawEllipse(QPointF(self.hover, y), 3, 3)
            if self.isSliderDown() or self.underMouse() or self.hasFocus():
                halo = QColor(color)
                halo.setAlpha(50)
                p.setBrush(halo)
                p.drawEllipse(QPointF(x, y), 11, 11)
            p.setBrush(color)
            p.drawEllipse(QPointF(x, y), 6.5, 6.5)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.setFocus()
        dx = e.position().x() - self.thumb()
        self.offset = dx if abs(dx) < 7 else 0
        self.setSliderDown(True)
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        self.hover = clamp(e.position().x(), 8, self.width() - 8)
        if self.isSliderDown():
            self.setValue(self.at(e.position().x() - self.offset))
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.isSliderDown():
            self.mouseMoveEvent(e)
            self.setSliderDown(False)
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class CaptionCanvas(QWidget):
    moved = Signal(object)
    selected = Signal(str)
    editStarted = Signal()

    def __init__(self, bilingual):
        super().__init__()
        self.bilingual = bilingual
        self.frame = QImage()
        self.cue = None
        self.area = self.handle = self.videoBox = QRectF()
        self.drag = None
        self.hot = None
        self.target = "text"
        self.message = "正在读取画面…"
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("画面与字幕，拖动移动，拖动四角缩放，方向键微调")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def setFrame(self, frame):
        self.frame = frame
        if frame.isNull():
            self.handle = self.videoBox = QRectF()
            self.hot = self.drag = None
            self.unsetCursor()
        self.refresh()

    def refresh(self):
        if not self.frame.isNull():
            self.geo = self.value.geometry(self.frame.width(), self.frame.height())
            if self.cue:
                self.layer, self.bounds = render_caption(self.geo, self.value, self.cue, self.bilingual)
            else:
                self.layer, self.bounds = QImage(), QRectF()
        self.update()

    def box(self):
        return self.videoBox if self.target == "video" else self.handle

    def corners(self):
        box = self.box()
        if box.isEmpty() or not self.value.custom:
            return []
        return [box.topLeft(), box.topRight(), box.bottomRight(), box.bottomLeft()]

    def paintEvent(self, e):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            view = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            clip = QPainterPath()
            clip.addRoundedRect(view, 12, 12)
            p.setClipPath(clip)
            p.fillRect(view, QColor("#0e0f16"))
            if self.frame.isNull():
                p.setPen(QColor("#bbb9ce"))
                p.setFont(font(14))
                p.drawText(view, Qt.AlignCenter, self.message)
                return
            g = self.geo
            r = min((view.width() - 24) / g.width, (view.height() - 24) / g.height)
            area = QRectF(0, 0, g.width * r, g.height * r)
            area.moveCenter(view.center())
            self.area = area
            p.save()
            p.setClipRect(area, Qt.IntersectClip)
            p.translate(area.topLeft())
            p.scale(r, r)
            p.fillRect(QRectF(0, 0, g.width, g.height), Qt.black)
            video = QRectF(g.left, g.video_top, g.video_width, g.video_height)
            p.drawImage(video, self.frame)
            if self.cue:
                p.drawImage(0, g.top, self.layer)
                self.handle = (
                    p.worldTransform().mapRect(self.bounds).adjusted(-7, -5, 7, 5).intersected(area)
                )
            else:
                self.handle = QRectF()
            self.videoBox = p.worldTransform().mapRect(video).intersected(area)
            p.restore()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#424354"), 1))
            p.drawRect(area)
            box = self.box()
            if not box.isEmpty() and (self.value.custom or self.hot or self.drag):
                ink = QColor("#8ce4d4" if self.target == "video" else "#c9acff")
                p.setPen(QPen(ink, 1.4, Qt.SolidLine if self.value.custom else Qt.DashLine))
                p.drawRect(box)
                p.setBrush(ink)
                p.setPen(QPen(QColor("#232230"), 1.3))
                for pt in self.corners():
                    p.drawRoundedRect(QRectF(pt.x() - 5, pt.y() - 5, 10, 10), 2.5, 2.5)
                if self.drag:
                    p.setPen(QPen(ink, 1, Qt.DashLine))
                    if (self.value.video_x if self.target == "video" else self.value.x) == 50:
                        p.drawLine(
                            QPointF(area.center().x(), area.top()),
                            QPointF(area.center().x(), area.bottom()),
                        )
                    if (self.value.video_y if self.target == "video" else self.value.y) == 50:
                        p.drawLine(
                            QPointF(area.left(), area.center().y()),
                            QPointF(area.right(), area.center().y()),
                        )

    def hit(self, pos):
        for index, pt in enumerate(self.corners()):
            if (pos - pt).manhattanLength() <= 15:
                return self.target, index
        if self.handle.contains(pos):
            return "text", None
        if self.value.custom and self.videoBox.contains(pos):
            return "video", None
        return None, None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pos = e.position()
        target, corner = self.hit(pos)
        if not target:
            return
        self.setFocus()
        self.selected.emit(target)
        self.editStarted.emit()
        self.drag = pos, self.value, corner, self.box().center()
        if corner is None:
            self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def moveAnchor(self, origin, dx, dy, snap=False):
        def coord(n, limit):
            if snap and abs(n - 50) < 0.8:
                return 50
            return round(clamp(n, limit, 100 - limit), 4)

        if self.target == "video":
            value = replace(
                origin, video_x=coord(origin.video_x + dx, 0), video_y=coord(origin.video_y + dy, 0)
            )
        else:
            value = replace(origin, x=coord(origin.x + dx, 8), y=coord(origin.y + dy, 4))
        self.moved.emit(value)

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.drag:
            start, origin, corner, center = self.drag
            if corner is None:
                delta = pos - start
                self.moveAnchor(
                    origin, 100 * delta.x() / self.area.width(), 100 * delta.y() / self.area.height(), True
                )
            else:
                delta = pos - center
                radius = start - center
                ratio = hypot(delta.x(), delta.y()) / max(1, hypot(radius.x(), radius.y()))
                if self.target == "video":
                    value = replace(
                        origin, video_scale=clamp(round(origin.video_scale * ratio, 1), 25, 200)
                    )
                else:
                    value = replace(origin, text_scale=clamp(round(origin.text_scale * ratio, 1), 40, 250))
                self.moved.emit(value)
        else:
            self.hot, corner = self.hit(pos)
            if corner is not None:
                self.setCursor(Qt.SizeFDiagCursor if corner % 2 == 0 else Qt.SizeBDiagCursor)
            else:
                self.setCursor(Qt.OpenHandCursor if self.hot else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        if self.drag and e.button() == Qt.LeftButton:
            self.mouseMoveEvent(e)
            self.drag = None
            self.mouseMoveEvent(e)

    def leaveEvent(self, e):
        self.hot = None
        self.update()

    def keyPressEvent(self, e):
        steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if e.key() in steps and not self.frame.isNull():
            if not e.isAutoRepeat():
                self.editStarted.emit()
            dx, dy = steps[e.key()]
            unit = 10 if e.modifiers() & Qt.ShiftModifier else 1
            self.moveAnchor(self.value, unit * 100 * dx / self.geo.width, unit * 100 * dy / self.geo.height)
        else:
            super().keyPressEvent(e)


class CaptionSheet(Sheet):
    def __init__(self, parent, source, cues, start, position, mode, place, layout, part, duration=None):
        super().__init__(parent)
        self.source, self.cues, self.start = source, cues, start
        self.starts = [c.start for c in cues]
        self.duration = max(1, int(duration or (cues[-1].end if cues else 1)))
        self.preset = Layout.preset(mode, place)
        self.current = (
            min(range(len(cues)), key=lambda i: max(0, cues[i].start - position, position - cues[i].end))
            if cues
            else None
        )
        self.longest = max(range(len(cues)), key=lambda i: cues[i].score) if cues else None
        height = 83 if mode == 1 else 89
        custom = (
            Layout(custom=True, video_scale=height, video_y=height / 2, y=(100 + height) / 2)
            if cues
            else Layout(custom=True)
        )
        self.modes = [self.preset, custom]
        self.value = layout if layout else self.modes[int(not cues)]
        self.target = "video" if self.value.custom else "text"
        self.history = []
        self.returnTime = None
        self.title(ui_text("export.edit"))
        self.v.setSpacing(10)
        self.styleSwitch = Segments([ui_text("layout.standard"), ui_text("layout.custom")], self.switch)
        self.styleSwitch.setFixedWidth(206)
        self.styleSwitch.setVisible(bool(cues))
        header = self.v.itemAt(0).widget().layout()
        header.insertWidget(1, self.styleSwitch)
        header.insertStretch(2, 1)
        self.canvas = CaptionCanvas(mode == 1)
        self.canvas.moved.connect(self.applyValue)
        self.canvas.selected.connect(self.choose)
        self.canvas.editStarted.connect(self.remember)
        self.v.addWidget(self.canvas, 1)

        def row():
            line = QHBoxLayout()
            line.setSpacing(12)
            self.v.addLayout(line)
            return line

        def action(line, label, callback, kind="normal", height=32):
            b = Button(label, kind)
            b.setFixedHeight(height)
            b.clicked.connect(callback)
            line.addWidget(b)
            return b

        tools = row()
        self.time = QLabel()
        self.time.setFixedWidth(83)
        self.time.setFont(font(13, mono=True))
        self.time.setStyleSheet("color:#8ce4d4;font:13px 'Cascadia Mono',Consolas")
        tools.addWidget(self.time)
        self.seek = Track(ui_text("layout.time"), True)
        self.seek.setRange(0, max(0, self.duration - 1))
        self.seek.setSingleStep(1000)
        self.seek.setPageStep(5000)
        self.seek.setToolTip("浏览原片时间 · 左右键每次 1 秒")
        self.seek.setValue(cues[self.current].middle if cues else int(position))
        tools.addWidget(self.seek, 1)
        end = QLabel(self.clock(self.start + self.duration))
        end.setStyleSheet("color:#9fa5bd;font:13px 'Cascadia Mono',Consolas")
        tools.addWidget(end)
        self.long = action(tools, ui_text("layout.long_line"), self.toggleLong)
        self.long.setFixedWidth(92)
        self.long.setVisible(bool(cues))
        self.seek.valueChanged.connect(self.select)
        self.seek.sliderReleased.connect(self.flushSeek)
        controls = row()
        self.layers = Segments([ui_text("layout.frame"), ui_text("export.subtitles")], self.chooseLayer)
        self.layers.setFixedWidth(156)
        controls.addWidget(self.layers)
        self.name = QLabel()
        controls.addWidget(self.name)
        self.adjust = Track(ui_text("captions.position"))
        self.adjust.sliderPressed.connect(self.remember)
        self.adjust.valueChanged.connect(self.adjusted)
        controls.addWidget(self.adjust, 1)
        self.amount = QLabel()
        self.amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.amount.setFixedWidth(61)
        self.amount.setStyleSheet("font:13px 'Cascadia Mono',Consolas;color:#d0bcff")
        controls.addWidget(self.amount)
        self.center = action(controls, ui_text("layout.center"), self.centerLayer)
        self.center.setToolTip("保留当前高度和缩放比例")
        actions = row()
        self.undo = action(actions, ui_text("layout.undo"), self.undoOne)
        self.undo.setShortcut("Ctrl+Z")
        self.undo.setToolTip("撤销上一步  Ctrl+Z")
        self.reset = action(actions, ui_text("layout.reset"), self.restore)
        self.hint = QLabel()
        self.hint.setStyleSheet("color:#aeb0c6;font-size:13px")
        actions.addWidget(self.hint)
        actions.addStretch()
        action(actions, ui_text("action.cancel"), self.reject, height=40)
        self.apply = action(
            actions,
            ui_text("layout.apply_range") if part else ui_text("layout.apply_all"),
            self.accept,
            "save",
            40,
        )
        self.apply.setEnabled(False)
        screen = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        h = min(828, screen.height() - 12)
        self.setFixedSize(min(1080, screen.width() - 12, max(720, round((h - 288) * 16 / 9) + 120)), h)
        self.fetch = QProcess(self)
        self.fetch.finished.connect(self.loaded)
        self.fetch.errorOccurred.connect(self.failed)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.readFrame)
        self.requested = None
        self.displayed = None
        self.applyValue(self.value)
        self.select(self.seek.value())

    @staticmethod
    def clock(ms):
        sec = ms // 1000
        return f"{sec // 3600:02}:{sec // 60 % 60:02}:{sec % 60:02}"

    def remember(self):
        if not self.history or self.history[-1] != self.value:
            self.history = (self.history + [self.value])[-64:]

    def undoOne(self):
        while self.history:
            value = self.history.pop()
            if value != self.value:
                self.applyValue(value)
                return
        self.undo.setDisabled(True)

    def choose(self, target):
        self.target = target if self.value.custom else "text"
        self.canvas.target = self.target
        self.layers.g.button(int(self.target == "text")).setChecked(True)
        self.canvas.update()
        self.syncAdjust()

    def chooseLayer(self, index):
        self.choose(("video", "text")[index])
        if index and self.cues and self.current is None:
            ms = self.seek.value()
            cue = min(self.cues, key=lambda c: max(0, c.start - ms, ms - c.end))
            self.seek.setValue(cue.middle)
        self.canvas.setFocus()

    def applyValue(self, value):
        self.value = value
        self.modes[int(value.custom)] = value
        self.styleSwitch.g.button(int(value.custom)).setChecked(True)
        self.canvas.value = value
        self.canvas.refresh()
        self.layers.setVisible(value.custom and bool(self.cues))
        self.hint.setText(
            "拖动画面或字幕，拖动四角缩放"
            if value.custom and self.cues
            else "拖动四角缩放画面"
            if value.custom
            else "拖动字幕，方向键微调"
        )
        self.undo.setEnabled(any(old != value for old in self.history))
        self.choose(self.target)

    def syncAdjust(self):
        v = self.value
        video = self.target == "video"
        self.adjust.blockSignals(True)
        if v.custom:
            self.adjust.setRange(*((250, 2000) if video else (400, 2500)))
            n = v.video_scale if video else v.text_scale
            label = ui_text("layout.scale")
        else:
            self.adjust.setRange(40, 960)
            n = v.y
            label = "距画面顶部"
        self.adjust.setValue(round(n * 10))
        self.adjust.blockSignals(False)
        self.name.setText(label)
        self.adjust.setAccessibleName(
            (ui_text("layout.frame") if video else ui_text("export.subtitles")) + ui_text("layout.scale")
            if v.custom
            else "字幕距顶部"
        )
        self.adjust.setToolTip("拖动四角也可缩放" if v.custom else "字幕中心距顶部的百分比")
        self.amount.setText(f"{n:.1f}%")
        self.center.setEnabled((v.video_x if video else v.x) != 50)

    def switch(self, index):
        if index == int(self.value.custom):
            return
        self.remember()
        self.target = "video" if index else "text"
        self.applyValue(self.modes[index])

    def adjusted(self, n):
        if not self.adjust.isSliderDown():
            self.remember()
        key = ("video_scale" if self.target == "video" else "text_scale") if self.value.custom else "y"
        self.applyValue(replace(self.value, **{key: n / 10}))

    def centerLayer(self):
        self.remember()
        self.applyValue(replace(self.value, **{"video_x" if self.target == "video" else "x": 50}))

    def restore(self):
        self.remember()
        self.applyValue(self.preset if self.cues else Layout(custom=True))

    def toggleLong(self):
        middle = self.cues[self.longest].middle
        if self.seek.value() != middle:
            self.returnTime = self.seek.value()
            self.seek.setValue(middle)
        elif self.returnTime is not None:
            self.seek.setValue(self.returnTime)

    def select(self, ms):
        self.time.setText(self.clock(self.start + ms))
        if self.cues:
            atLong = ms == self.cues[self.longest].middle
            self.long.setText(
                ui_text("layout.restore")
                if atLong and self.returnTime is not None
                else ui_text("layout.long_line")
            )
            self.long.setEnabled(not atLong or self.returnTime is not None)
        if not self.delay.isActive():
            self.delay.start(45 if self.requested is not None else 0)

    def flushSeek(self):
        self.delay.start(0)

    def readFrame(self):
        if self.fetch.state() != QProcess.NotRunning or self.seek.value() == self.displayed:
            return
        self.requested = self.seek.value()
        # The final timestamp can be beyond the last decodable frame.
        t = (self.start + min(self.requested, max(0, self.duration - 65))) / 1000
        self.fetch.start(ff, still_args(self.source, t))

    def loaded(self, code, status):
        raw = self.fetch.readAllStandardOutput()
        self.fetch.readAllStandardError()
        if not self.isVisible():
            return
        if self.requested != self.seek.value() and not self.seek.isSliderDown():
            self.delay.start(0)
            return
        frame = QImage.fromData(raw)
        if code or frame.isNull():
            self.failed()
        else:
            # Commit picture and cue together. A stale subprocess cannot replace
            # a newer selection, and scrubbing never updates the transforms.
            self.displayed = self.requested
            idx = bisect_right(self.starts, self.displayed) - 1
            self.current = idx if idx >= 0 and self.displayed < self.cues[idx].end else None
            self.canvas.cue = self.cues[idx] if self.current is not None else None
            self.canvas.setFrame(frame)
            self.apply.setEnabled(True)
        if self.requested != self.seek.value():
            self.delay.start(0)

    def failed(self, *_):
        if not self.isVisible():
            return
        self.displayed = None
        self.canvas.message = "无法读取这一帧，请换个时间预览"
        self.canvas.setFrame(QImage())
        self.apply.setEnabled(False)

    def hideEvent(self, event):
        self.delay.stop()
        if self.fetch.state() != QProcess.NotRunning:
            self.fetch.kill()
            self.fetch.waitForFinished(1000)
        super().hideEvent(event)
