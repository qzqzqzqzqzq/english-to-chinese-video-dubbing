"""Release checks, in-app update confirmation and optional project support."""

import queue
import re
import threading
import time
from html import escape

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QTextEdit, QVBoxLayout, QWidget
from shiboken6 import isValid

import shengying.infrastructure.updates.github as service
from shengying.presentation.animations.project import Action, Artwork
from shengying.presentation.components.buttons import Button, HoverHint, win_button
from shengying.presentation.components.chrome import TitleRow
from shengying.presentation.components.sheets import Sheet
from shengying.presentation.components.switch import Switch
from shengying.presentation.i18n import ui_text


def background(owner, work, done):
    """Use the GUI thread only for displaying the result."""
    result = queue.SimpleQueue()
    timer = QTimer(owner)

    def collect():
        try:
            value, error = result.get_nowait()
        except queue.Empty:
            return
        timer.stop()
        timer.deleteLater()
        done(value, error)

    def worker():
        try:
            result.put((work(), None))
        except service.ProjectError as exc:
            result.put((None, str(exc)))
        except Exception:
            result.put((None, "操作未完成，请稍后再试。"))

    timer.timeout.connect(collect)
    timer.start(80)
    threading.Thread(target=worker, daemon=True).start()


def label(text, color="#b9bbce", size=14):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(True)
    w.setStyleSheet(f"color:{color};font-size:{size}px")
    return w


def row(layout):
    line = QHBoxLayout()
    line.setSpacing(10)
    layout.addLayout(line)
    return line


def button(line, text, callback, kind="normal"):
    b = Button(text, kind)
    b.clicked.connect(callback)
    line.addWidget(b)
    return b


def open_page(url):
    return QDesktopServices.openUrl(QUrl(url))


def invite_due(prefs):
    if prefs.value("project/asked", False, type=bool):
        return False
    count = prefs.value("project/videos", 0, type=int) + 1
    prefs.setValue("project/videos", count)
    return count >= 3


def action(line, text, symbol, callback, kind="normal"):
    b = Action(text, symbol, kind)
    b.clicked.connect(callback)
    line.addWidget(b)
    return b


def hero(sheet, scene, title):
    sheet.setWindowTitle(title)
    sheet.v.setContentsMargins(0, 0, 0, 0)
    sheet.v.setSpacing(0)
    art = Artwork(scene)
    sheet.v.addWidget(art)
    bar = TitleRow(art)
    header = QHBoxLayout(bar)
    header.setContentsMargins(12, 3, 12, 0)
    header.addStretch()
    win_button(header, "close", ui_text("window.close"), sheet.reject)
    layout = QVBoxLayout(art)
    layout.setContentsMargins(0, 3, 0, 0)
    layout.addWidget(bar)
    layout.addStretch()
    body = QVBoxLayout()
    body.setSpacing(12)
    body.setContentsMargins(24, 0, 24, 23)
    sheet.v.addLayout(body)
    return art, body


class Status(QLabel):
    """An empty status takes up no space and never opens a separate dialog."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet("color:#bfb6de;font-size:13px")
        self.setWordWrap(True)
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


class Support(Sheet):
    def __init__(self, parent, account, starred):
        super().__init__(parent)
        self.setFixedWidth(434)
        self.account = account
        self.art, body = hero(self, "star", ui_text("project.support"))
        self.head = label(ui_text("project.invite"), "#faf7ff", 21)
        self.head.setWordWrap(False)
        self.head.setStyleSheet("font:21px 'Noto Sans SC Medium','Microsoft YaHei UI';color:#faf7ff")
        self.head.setAlignment(Qt.AlignCenter)
        body.addWidget(self.head)
        self.info = Status()
        self.info.setAlignment(Qt.AlignCenter)
        body.addWidget(self.info)
        body.addSpacing(1)
        line = row(body)
        line.addStretch()
        self.dismiss = button(line, ui_text("project.decline"), self.reject, "quiet")
        self.dismiss.setFixedWidth(92)
        self.go = action(line, ui_text("project.accept"), "star", self.submit, "save")
        self.go.setFixedWidth(188)
        self.art.action = self.go
        line.addStretch()
        if starred:
            self.thanks()
        elif account:
            hint = f"使用 @{account} 为声映添加 GitHub Star"
            self.go.setAccessibleDescription(hint)
            self.go.setToolTip(hint)
            self.hint = HoverHint(self.panel)
            self.go.installEventFilter(self.hint)
        else:
            self.web()

    def web(self, message=""):
        self.account = ""
        self.info.setText(message)
        self.go.setText("前往 GitHub 点 Star")
        self.go.setToolTip("")
        self.go.setAccessibleDescription("打开声映的 GitHub 项目页")
        self.go.busy(False)

    def submit(self):
        if not self.account:
            if open_page(service.HOME):
                self.accept()
            else:
                self.info.setText("未能打开浏览器，请稍后重试。")
            return
        account = self.account
        self.go.busy(True)
        self.go.setText("正在点亮")
        background(self, lambda: service.star_after_click(account), self.finishedStar)

    def finishedStar(self, ok, error):
        if ok:
            self.thanks()
        else:
            self.web("可以前往 GitHub 查看 Star 状态。")

    def thanks(self):
        self.head.setText("谢谢你的 Star！")
        self.info.setText("")
        self.go.busy(False)
        self.go.hide()
        self.art.action = None
        self.dismiss.kind = "normal"
        self.dismiss.setText(ui_text("action.done"))
        self.dismiss.setFixedWidth(136)
        self.art.celebrate()


def support(parent, prefs, state, automatic=False):
    account, starred = state
    prefs.setValue("project/asked", True)
    prefs.sync()
    if starred and automatic:
        return
    dlg = Support(parent, account, starred)
    dlg.exec()
    dlg.deleteLater()


def available(prefs):
    tag = prefs.value("updates/latest", "")
    if not tag or tag == prefs.value("updates/skip", ""):
        return None
    try:
        item = service.Release(tag, prefs.value("updates/notes", ""))
        if item.newer:
            return item
    except service.ProjectError:
        pass
    return None


class ProjectHub(QObject):
    changed = Signal()

    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.checking = False
        self.asking = False
        self.restart = False
        self.clock = QTimer(self, interval=3600000)
        self.clock.timeout.connect(self.autoCheck)

    @property
    def prefs(self):
        return self.studio.prefs

    def start(self):
        self.clock.start()
        QTimer.singleShot(2300, self.autoCheck)

    def autoCheck(self):
        if not self.prefs.value("updates/auto", True, type=bool):
            return
        self.changed.emit()
        elapsed = time.time() - self.prefs.value("updates/attempt", 0.0, type=float)
        if 0 <= elapsed < 86400 or self.studio.busy:
            return
        self.check()

    def check(self, callback=None):
        if self.checking:
            if callback:
                callback(None, "正在检查更新，请稍后再试。")
            return
        self.checking = True
        self.prefs.setValue("updates/attempt", time.time())

        def checked(item, error):
            self.checking = False
            if not error:
                self.prefs.setValue("updates/latest", item.tag if item else "")
                self.prefs.setValue("updates/notes", item.notes if item else "")
                self.changed.emit()
            if callback:
                callback(item, error)

        background(self, service.latest, checked)

    def showUpdate(self, parent, item):
        if not item or self.studio.busy:
            return
        dlg = ReleaseSheet(parent, item)
        if parent is not self.studio and parent.pendingEdits():
            dlg.status.setText("请先保存刚才修改的设置，再更新并重启。")
            dlg.install.setEnabled(False)
        if dlg.exec():
            self.restart = True
            if parent is not self.studio:
                parent.reject()
            self.studio.close()
        elif dlg.skipped:
            self.prefs.setValue("updates/skip", item.tag)
            self.changed.emit()
        dlg.deleteLater()

    def exported(self):
        if self.asking or not invite_due(self.prefs):
            return
        self.asking = True

        def checked(state, error):
            self.asking = False
            w = self.studio
            if not state or self.prefs.value("project/asked", False, type=bool):
                return
            if not w.isVisible() or w.busy or w.isMinimized() or QApplication.activeModalWidget():
                return
            support(w, self.prefs, state, automatic=True)

        background(self, service.star_status, checked)


def notesView(parent, notes, width):
    view = QTextEdit(parent)
    view.setReadOnly(True)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setStyleSheet("""
        QTextEdit{border:0;background:transparent;color:#d9dbea;
            font:14px 'MiSans','Noto Sans SC','Microsoft YaHei UI'}
        QScrollBar:vertical{width:5px;background:transparent}
        QScrollBar::handle:vertical{background:#4d4b64;border-radius:2px;min-height:18px}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
    """)
    # Accept text only. Even Markdown containing remote images is never loaded.
    parts = []
    for text in notes.splitlines():
        text = text.strip()
        if not text:
            continue
        heading = text.startswith("#")
        text = re.sub(r"^(?:#+|[-*·•+]|\d+\.)\s+", "", text)
        text = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", text).replace("**", "").replace("\x60", "")
        if not text.strip():
            continue
        prefix = "" if heading else '<span style="color:#b697ff">•</span>&nbsp;&nbsp;'
        parts.append('<p style="margin:0 0 8px;line-height:145%">' + prefix + escape(text) + "</p>")
    view.document().setDocumentMargin(0)
    view.setHtml("".join(parts))
    # The hidden editor initially has a 100 px viewport. Measure at final width.
    view.ensurePolished()
    measure = view.document().clone()
    measure.setTextWidth(width)
    view.setFixedHeight(min(193, round(measure.size().height()) + 7))
    if not parts:
        view.hide()
    return view


class ReleaseSheet(Sheet):
    def __init__(self, parent, item):
        super().__init__(parent)
        self.item = item
        self.skipped = False
        self.installing = False
        self.setFixedWidth(526)
        self.art, body = hero(self, "release", "发现新版本")
        text = QVBoxLayout()
        text.setSpacing(3)
        text.setContentsMargins(26, 0, 0, 0)
        text.addWidget(label("发现新版本", "#c4b7ff", 14))
        title = label("声映  " + item.tag, "#ffffff", 26)
        title.setStyleSheet("font:25px 'Noto Sans SC Medium','Microsoft YaHei UI';color:#fcfaff")
        text.addWidget(title)
        text.addWidget(label("当前版本  v" + service.VERSION, "#b7b7cf", 13))
        container = self.art.layout()
        container.insertLayout(1, text)
        container.setSpacing(0)
        container.itemAt(0).widget().setFixedHeight(36)
        git = bool((service.ROOT / ".git").exists() and service.executable("git"))
        self.notes = notesView(self.panel, item.notes, 428)
        heading = row(body)
        if not self.notes.isHidden():
            heading.addWidget(label("更新内容", "#f1ecff", 16))
        heading.addStretch()
        body.addWidget(self.notes)
        self.status = Status()
        body.addWidget(self.status)
        divider(body)
        line = row(body)
        self.skip = button(line, ui_text("project.skip"), self.skipVersion, "quiet")
        line.addStretch()
        self.install = action(line, ui_text("project.install"), "update", self.confirm, "save")
        self.install.setVisible(git)
        self.link = action(
            heading if git and not self.notes.isHidden() else line,
            "发布说明" if git else "前往发布页",
            "external",
            lambda: open_page(item.page),
            "quiet" if git else "save",
        )

    def skipVersion(self):
        self.skipped = True
        self.reject()

    def reject(self):
        if not self.installing:
            super().reject()

    def confirm(self):
        self.installing = True
        self.install.busy(True)
        self.skip.setDisabled(True)
        self.status.setText("正在核对版本并下载更新…")
        item = self.item

        def update():
            latest = service.latest()
            if not latest or latest.tag != item.tag:
                raise service.ProjectError("发布版本有变化，请重新检查更新。")
            service.install_release(item)

        background(self, update, self.complete)

    def complete(self, _, error):
        self.installing = False
        if error:
            self.status.setText(error)
            self.skip.setEnabled(True)
            self.install.busy(False)
            self.adjustSize()
        else:
            self.accept()


def divider(layout):
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet("background:#343541")
    layout.addWidget(line)


class About(QWidget):
    def __init__(self, settings, hub):
        super().__init__()
        self.hub = hub
        self.prefs = settings.prefs
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 5, 0, 6)
        layout.setSpacing(15)
        self.art = Artwork("brand")
        header = QHBoxLayout(self.art)
        header.setContentsMargins(21, 0, 0, 0)
        header.setSpacing(15)
        logo = QLabel()
        logo.setPixmap(settings.windowIcon().pixmap(QSize(54, 54), self.devicePixelRatioF()))
        header.addWidget(logo)
        stack = QVBoxLayout()
        header.addLayout(stack)
        stack.setSpacing(5)
        stack.addStretch()
        line = row(stack)
        title = label(ui_text("app.name"))
        title.setStyleSheet("font:23px 'Noto Sans SC Medium','Microsoft YaHei UI';color:#faf8ff")
        line.addWidget(title)
        self.version = label("v" + service.VERSION)
        self.version.setWordWrap(False)
        self.version.setStyleSheet(
            "background:#554a76;color:#ede7ff;border-radius:9px;font-size:12px;padding:1px 8px"
        )
        line.addWidget(self.version, 0, Qt.AlignVCenter)
        line.addStretch()
        stack.addWidget(label("英文视频转中文配音", "#cfc6ef", 13))
        stack.addStretch()
        header.addStretch()
        layout.addWidget(self.art)

        def section():
            card = QFrame()
            card.setObjectName("aboutSection")
            card.setStyleSheet(
                "QFrame#aboutSection{border-radius:14px;background:#232531;border:1px solid #323441}"
            )
            layout.addWidget(card)
            content = QVBoxLayout(card)
            content.setContentsMargins(17, 13, 17, 13)
            content.setSpacing(11)
            return content

        content = section()
        line = row(content)
        stack = QVBoxLayout()
        stack.setSpacing(2)
        line.addLayout(stack, 1)
        stack.addWidget(label(ui_text("project.update"), "#f6f3ff", 16))
        self.info = Status()
        stack.addWidget(self.info)
        self.view = action(line, ui_text("project.view"), "update", self.viewRelease, "save")
        self.check = action(line, ui_text("project.check"), "refresh", self.manual)
        divider(content)
        self.auto = Switch(ui_text("project.auto"))
        self.auto.setChecked(self.prefs.value("updates/auto", True, type=bool))
        self.auto.moveThumb(float(self.auto.isChecked()))
        content.addWidget(self.auto)
        line = row(section())
        line.addWidget(label(ui_text("project.open"), "#eeecf8", 16), 1)
        action(line, "GitHub", "external", lambda: open_page(service.HOME), "quiet")
        self.star = action(line, ui_text("project.star"), "star", self.openSupport, "save")
        self.star.setFixedWidth(165)
        layout.addStretch()
        if hub:
            hub.changed.connect(self.sync)
        self.sync()

    def sync(self):
        item = available(self.prefs)
        self.view.setVisible(bool(item and self.hub))
        self.info.setText("可更新至 " + item.tag if item and self.hub else "")

    def viewRelease(self):
        self.hub.showUpdate(self.window(), available(self.prefs))

    def ready(self):
        window = self.window()
        return (
            self.isVisible()
            and window._closing is None
            and QApplication.activeModalWidget() in (None, window)
        )

    def manual(self):
        self.check.busy(True)
        self.view.setDisabled(True)
        self.info.setText("")

        def checked(item, error):
            if not isValid(self):
                return
            self.view.setEnabled(True)
            self.check.busy(False)
            if not self.ready():
                return
            if error:
                self.info.setText("暂时无法检查，请稍后再试")
            elif not item or not item.newer:
                self.info.setText("暂无新版本")
            elif self.hub:
                self.info.setText("可更新至 " + item.tag)
                self.hub.showUpdate(self.window(), item)
            else:
                self.info.setText("发现新版本 " + item.tag)

        if self.hub:
            self.hub.check(checked)
        else:
            background(self, service.latest, checked)

    def openSupport(self):
        self.star.busy(True)

        def checked(state, error):
            self.star.busy(False)
            if self.ready():
                support(self.window(), self.prefs, state or ("", None))

        background(self, service.star_status, checked)
