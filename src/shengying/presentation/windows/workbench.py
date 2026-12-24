from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from shengying.presentation.animations.motion import MotionCard, preference
from shengying.presentation.components.buttons import Button, HoverHint, Segments, win_button
from shengying.presentation.components.chrome import ResizeHandles, TitleRow
from shengying.presentation.components.icons import icon
from shengying.presentation.components.screen import Screen
from shengying.presentation.components.task import Track
from shengying.presentation.components.timeline import Wave
from shengying.presentation.dialogs.project import available
from shengying.presentation.i18n import ui_text


def row(parent, col=False, gap=10, pad=0):
    l = QVBoxLayout() if col else QHBoxLayout()
    l.setSpacing(gap)
    l.setContentsMargins(pad, pad, pad, pad)
    if isinstance(parent, QWidget):
        parent.setLayout(l)
    else:
        parent.addLayout(l)
    return l


def label(l, t, tag="text", stretch=0):
    w = QLabel(t)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(tag)
    l.addWidget(w, stretch)
    if stretch:
        w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return w


def btn(l, t, fn, tag="", sym="", tip=""):
    b = Button(t, tag)
    b.setObjectName(tag)
    b.clicked.connect(fn)
    b.setCursor(Qt.PointingHandCursor)
    l.addWidget(b)
    if sym:
        b.setIcon(icon(sym))
        b.setIconSize(QSize(19, 19))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if tag == "transport":
        b.setIconSize(QSize(24, 24))
        b.setProperty("forward", sym == "next")
    if tag == "tool":
        b.setProperty("symbol", sym)
        b.setIconSize(QSize(18, 18))
    return b


def panel(l, stretch=0, pad=16):
    f = QFrame()
    f.setObjectName("box")
    l.addWidget(f, stretch)
    return row(f, True, 12, pad)


def tabs(l, names, fn):
    f = Segments(names, fn)
    l.addWidget(f)
    return f.g


class WorkbenchView(QWidget):
    """Build the studio surface and connect controls after the view model is bound."""

    def setup_view(self):
        main = row(self, True, 13)
        main.setContentsMargins(21, 8, 21, 16)
        self.build_header(main)
        mid = row(main, False, 18)
        left = row(mid, True, 8)
        mid.setStretch(0, 1)
        self.build_player(left)
        self.build_sidebar(mid)
        self.build_timeline(main)
        self.build_footer(main)
        self.bind_shortcuts()

    def build_header(self, main):
        self.titlebar = TitleRow(self)
        main.addWidget(self.titlebar)
        head = row(self.titlebar, False, 10)
        brand = label(head, "")
        brand.setPixmap(self.windowIcon().pixmap(QSize(32, 32), self.devicePixelRatioF()))
        label(head, ui_text("app.name"), "title")
        label(head, ui_text("app.purpose"), "purpose")
        head.addSpacing(4)
        label(head, "", "sep").setFixedSize(1, 18)
        head.addSpacing(4)
        self.filename = label(head, ui_text("app.file"), "file", 1)
        for title in self.titlebar.findChildren(QLabel):
            title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.newVersion = btn(
            head, ui_text("app.update"), lambda: self.hub.showUpdate(self, available(self.prefs)), "save"
        )
        self.newVersion.hide()
        self.hub.changed.connect(self.updateBadge)
        self.open = btn(head, "", self.reveal, "icon", "open", ui_text("app.folder"))
        self.open.setEnabled(False)
        self.settings = btn(
            head, ui_text("app.settings"), self.configure, "", "settings", ui_text("app.preferences")
        )
        self.add = btn(head, ui_text("app.import"), self.choose, "", "add")
        head.addSpacing(5)
        label(head, "", "sep").setFixedSize(1, 19)
        chrome = row(head, False, 4)
        win_button(chrome, "min", ui_text("window.minimize"), self.showMinimized)
        self.maximize = win_button(chrome, "max", ui_text("window.maximize"), self.titlebar.zoom)
        win_button(chrome, "close", ui_text("window.close"), self.close)

    def build_player(self, left):
        self.stack = QStackedWidget()
        self.stack.setMinimumHeight(180)
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.empty = QPushButton(ui_text("app.drag"))
        self.empty.setObjectName("empty")
        self.empty.clicked.connect(self.choose)
        self.video = Screen()
        self.video.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.video)
        left.addWidget(self.stack, 1)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.video.sink)
        self.video.clicked.connect(self.playback.toggle)
        self.video.expand.connect(self.theatre)
        self.player.mediaStatusChanged.connect(
            lambda s: QTimer.singleShot(0, lambda: self.playback.loaded(s))
        )
        self.player.positionChanged.connect(self.playback.position)
        self.player.errorOccurred.connect(
            lambda e, t: self.status(0, "播放器  ·  " + t[:60]) if not self.busy else None
        )
        self.dubPlayer = QMediaPlayer(self)
        self.dubOutput = QAudioOutput(self)
        self.dubPlayer.setAudioOutput(self.dubOutput)
        self.player.playbackStateChanged.connect(self.playback.sync_audio)
        ctrl = row(left, False, 0)
        lead = QWidget()
        lead.setFixedWidth(176)
        ctrl.addWidget(lead)
        lead = row(lead, False, 5)
        self.clock = label(lead, "00:00:00", "mono")
        self.totalTime = label(lead, " /  00:00:00", "text")
        lead.addStretch()
        ctrl.addStretch(1)
        transport = row(ctrl, False, 13)
        self.back = btn(
            transport, "", lambda: self.playback.skip(-5000), "transport", "back", ui_text("player.back")
        )
        self.play = btn(transport, "", self.playback.toggle, "play", "", ui_text("player.play"))
        self.play.setIconSize(QSize(20, 20))
        self.play.setFixedSize(44, 44)
        self.player.playbackStateChanged.connect(self.playback.play_icon)
        self.playback.play_icon()
        self.forward = btn(
            transport, "", lambda: self.playback.skip(5000), "transport", "next", ui_text("player.forward")
        )
        ctrl.addStretch(1)
        trail = QWidget()
        trail.setFixedWidth(176)
        ctrl.addWidget(trail)
        trail = row(trail, False, 9)
        trail.addStretch()
        self.mute = btn(trail, "", self.playback.silence, "icon", "volume", ui_text("player.mute"))
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setFixedWidth(72)
        self.volume.setRange(0, 100)
        self.volume.setValue(78)
        self.audio.setVolume(0.78)
        self.volume.valueChanged.connect(self.playback.change_volume)
        trail.addWidget(self.volume)
        btn(trail, "", self.theatre, "icon", "expand", ui_text("player.theater"))

    def build_sidebar(self, mid):
        self.right = panel(mid, 0, 17)
        r = self.right
        r.setSpacing(11)
        self.side = r.parentWidget()
        self.side.setFixedWidth(296)
        lang = row(r)
        label(lang, ui_text("source.english"), "caption")
        label(lang, "→", "purple")
        label(lang, ui_text("source.mandarin"), "caption", 1)
        self.res = label(lang, "", "text")
        self.sig = MotionCard(preference(self.prefs))
        r.addWidget(self.sig, 1)
        self.sig.frameChanged.connect(self.syncMotion)
        self.editor = QWidget()
        r.addWidget(self.editor)
        opts = row(self.editor, True, 11)
        label(opts, ui_text("scope.title"), "caption")
        self.scope = tabs(opts, [ui_text("scope.full"), ui_text("scope.selection")], self.mode)
        self.rangeBox = QWidget()
        opts.addWidget(self.rangeBox)
        rr = row(self.rangeBox, False, 5)
        self.edits = []
        for i in range(2):
            if i:
                label(rr, "–")
            w = QTimeEdit()
            w.setDisplayFormat("HH:mm:ss.zzz")
            w.setButtonSymbols(QAbstractSpinBox.NoButtons)
            w.setAlignment(Qt.AlignCenter)
            w.setKeyboardTracking(False)
            w.timeChanged.connect(lambda t, i=i: self.typed(i, t))
            rr.addWidget(w, 1)
            self.edits.append(w)
        self.rangeBox.hide()
        label(opts, ui_text("captions.title"), "caption")
        self.subs = tabs(
            opts,
            [ui_text("captions.chinese"), ui_text("captions.bilingual"), ui_text("captions.off")],
            lambda i: self.align.parent().setVisible(i != 2),
        )
        loc = row(opts)
        self.place = label(loc, ui_text("captions.position"), "text", 1)
        self.align = tabs(loc, [ui_text("captions.bottom"), ui_text("captions.top")], lambda i: None)
        self.align.parent().setFixedWidth(148)
        self.subs.idClicked.connect(lambda i: self.place.setVisible(i != 2))
        self.summary = QWidget()
        r.addWidget(self.summary)
        self.summary.hide()
        summary = row(self.summary, True, 9)
        for title, field in [
            (ui_text("scope.title"), "scopeNote"),
            (ui_text("captions.title"), "subsNote"),
        ]:
            line = row(summary)
            label(line, title, "text", 1)
            setattr(self, field, label(line, "", "caption"))
        self.spacer = r.count()
        r.addStretch()
        line = row(r)
        self.savedLabel = label(line, ui_text("source.duration"))
        line.addStretch()
        self.duration = label(line, "00:00:00", "purple")
        self.go = btn(r, ui_text("action.generate"), self.start, "primary")
        self.go.setIcon(icon("logo", "#291e48"))
        self.go.setEnabled(False)

    def build_timeline(self, main):
        tl = panel(main, 0, 12)
        tl.setSpacing(6)
        top = row(tl, False, 5)
        self.compare = tabs(
            top,
            [ui_text("player.original"), ui_text("player.render")],
            lambda i: self.playback.switch(bool(i)),
        )
        self.before = self.compare.button(0)
        self.after = self.compare.button(1)
        self.compare.parent().setFixedWidth(148)
        self.after.setEnabled(False)
        top.addSpacing(7)
        self.trimTools = QFrame()
        self.trimTools.setObjectName("trimStrip")
        top.addWidget(self.trimTools)
        trim = row(self.trimTools, False, 2, 3)
        self.cutIn = btn(trim, "", lambda: self.mark(0), "tool", "in", ui_text("timeline.in"))
        self.cutOut = btn(trim, "", lambda: self.mark(1), "tool", "out", ui_text("timeline.out"))
        divider = label(trim, "", "sep")
        divider.setFixedSize(1, 16)
        self.preview = btn(trim, "", self.playback.play_range, "tool", "preview", ui_text("timeline.play"))
        self.preview.setIcon(icon("preview", "#c6b2ff"))
        top.addSpacing(8)
        self.hint = label(top, "", "mono", 1)
        strip = QFrame()
        strip.setObjectName("zoomStrip")
        top.addWidget(strip)
        zoom = row(strip, False, 3, 3)
        self.fitView = btn(zoom, "", lambda: self.wave.fit(), "tool", "fit", ui_text("timeline.fit"))
        self.zoomRule = label(zoom, "", "sep")
        self.zoomRule.setFixedSize(1, 16)
        self.zoomOut = btn(
            zoom, "", lambda: self.wave.zoom(1.8), "tool", "zoomOut", ui_text("timeline.zoom_out")
        )
        self.zoomSlider = QSlider(Qt.Horizontal)
        self.zoomSlider.setObjectName("zoom")
        self.zoomSlider.setRange(0, 1000)
        self.zoomSlider.setFixedWidth(78)
        self.zoomSlider.setToolTip(ui_text("timeline.drag"))
        self.zoomSlider.setAccessibleName(ui_text("timeline.zoom"))
        zoom.addWidget(self.zoomSlider)
        self.zoomSlider.valueChanged.connect(self.zoomTo)
        self.zoomIn = btn(
            zoom, "", lambda: self.wave.zoom(0.55), "tool", "zoomIn", ui_text("timeline.zoom_in")
        )
        self.wave = Wave()
        tl.addWidget(self.wave)
        self.wave.seek.connect(self.playback.seek)
        self.wave.cut.connect(self.cut)
        self.wave.viewChanged.connect(self.syncZoom)
        self.wave.setToolTip(ui_text("timeline.instructions"))

    def build_footer(self, main):
        self.footer = QWidget()
        main.addWidget(self.footer)
        footer = row(self.footer, False, 13)
        self.state = label(footer, "", "text", 3)
        self.retry = btn(footer, ui_text("action.retry"), self.retryNow, "inline")
        self.retry.hide()
        self.waiting = None
        self.eta = label(footer, "")
        self.eta.setStyleSheet("color:#c9bcff")
        self.elapsed = label(footer, "")
        self.bar = Track()
        footer.addWidget(self.bar, 1)
        self.pct = label(footer, "", "purple")
        self.pct.setFixedWidth(44)
        self.pct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.footer.hide()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(500)

    def bind_shortcuts(self):
        for key, fn in [
            ("Space", self.playback.toggle),
            ("M", self.playback.silence),
            ("F", self.theatre),
            ("Escape", lambda: self.theatre() if self.full else None),
            ("I", lambda: self.mark(0)),
            ("O", lambda: self.mark(1)),
            ("R", self.playback.play_range),
            ("Left", lambda: self.playback.skip(-5000)),
            ("Right", lambda: self.playback.skip(5000)),
            ("Ctrl+O", self.choose),
            ("Tab", self.playback.compare_switch),
        ]:
            if key == "Tab":
                key = "Ctrl+Tab"
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
        self.before.setToolTip(ui_text("player.source_tip"))
        self.after.setToolTip(ui_text("player.dub_tip"))
        self.scope.button(0).setToolTip(ui_text("scope.full_tip"))
        self.scope.button(1).setToolTip(ui_text("scope.selection_tip"))
        self.hoverHint = HoverHint(self)
        for control in [*self.findChildren(Button), self.zoomSlider]:
            control.installEventFilter(self.hoverHint)
        self.handles = ResizeHandles(self)
