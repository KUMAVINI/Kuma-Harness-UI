"""What changed in a new version, and the button that installs it."""

import threading

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout

import updates
from history_ui import Preview
from interface import btn, label
from lang import tr


class UpdateDialog(QDialog):
    """Accepted once the new version is ready; command then installs it after the app has closed."""

    def __init__(self, w):
        super().__init__(w)
        from mcp_ui import Job

        self.w = w
        self.found = self.command = None
        self.cancel = threading.Event()
        self.setWindowTitle(tr("업데이트"))
        self.resize(620, 520)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        self.title = label(tr("업데이트"), "title")
        v.addWidget(self.title)
        v.addWidget(label(tr("지금 버전 {0}", updates.VERSION)))
        self.text = Preview()
        self.text.anchorClicked.connect(lambda url: url.scheme() == "https" and QDesktopServices.openUrl(url))
        v.addWidget(self.text, 1)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(5)
        self.bar.setTextVisible(False)
        self.bar.hide()
        v.addWidget(self.bar)
        self.note = label(tr("확인하는 중…"), "notice")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        foot = QHBoxLayout()
        foot.addWidget(btn(tr("받는 페이지"), updates.open_page, "arrow", "soft"))
        foot.addStretch()
        foot.addWidget(btn(tr("취소"), self.reject, kind="soft"))
        self.go = btn(tr("업데이트"), self.start, "arrow", "primary", "#231914")
        self.go.setEnabled(False)
        foot.addWidget(self.go)
        v.addLayout(foot)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.asking, self.getting = Job(self), Job(self)
        self.asking.done.connect(self.show_release)
        self.getting.done.connect(self.ready)
        self.getting.progress.connect(self.advance)
        self.asking.run(lambda _: updates.release())

    def show_release(self, found, error):
        if error:
            self.note.setText(tr("확인하지 못했습니다. 인터넷 연결을 확인하세요."))
            return
        if not updates.newer(found["tag"]):
            self.note.setText(tr("지금 버전 {0}이 최신입니다.", updates.VERSION))
            return
        self.found = found
        self.title.setText(tr("새 버전 {0}", ".".join(map(str, updates.number(found["tag"])))))
        self.write(found["text"])
        self.go.setEnabled(bool(found["file"]))
        self.note.setText(
            tr("대화, 모델, 설정은 그대로 둡니다. 앱이 닫혔다가 업데이트가 끝나면 다시 켜집니다.") if found["file"]
            else tr("이 버전은 앱에서 설치할 수 없습니다. 받는 페이지에서 ZIP을 받아 주세요.")
        )

    def write(self, text):
        self.text.setMarkdown(text)
        light = QTextCharFormat()  # Links come out dark blue, which is hard to read here.
        light.setForeground(QColor("#9ecbff"))
        links, block = [], self.text.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                piece = it.fragment()
                if piece.charFormat().isAnchor():
                    links.append((piece.position(), piece.length()))
                it += 1
            block = block.next()
        for at, size in links:
            cursor = QTextCursor(self.text.document())
            cursor.setPosition(at)
            cursor.setPosition(at + size, QTextCursor.KeepAnchor)
            cursor.mergeCharFormat(light)

    def blocked(self):
        """True, with the reason shown, while closing the app would cut something off."""
        reasons = self.w.closing_reasons()
        if reasons:
            self.stop("\n".join([tr("지금은 업데이트할 수 없습니다. 끝난 뒤 다시 누르세요."), *reasons]))
        return bool(reasons)

    def stop(self, text):
        self.bar.hide()
        self.go.setEnabled(True)
        self.note.setText(text)

    def start(self):
        if self.blocked():
            return
        self.go.setEnabled(False)
        self.bar.show()
        self.advance("0")
        found, folder, cancel = self.found, updates.home(), self.cancel
        self.getting.run(lambda report: updates.prepare(found, folder, cancel, report))

    def advance(self, percent):
        self.bar.setValue(int(percent))
        self.note.setText(tr("받는 중… {0}%", percent))

    def ready(self, command, error):
        if self.cancel.is_set():
            return
        if error:
            self.stop(error)
        elif not self.blocked():  # The phone may have asked for a picture meanwhile.
            self.command = command
            QTimer.singleShot(0, self.accept)

    def reject(self):
        self.cancel.set()
        super().reject()
