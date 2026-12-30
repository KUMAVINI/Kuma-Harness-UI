"""The recent images in the studio: what is marked, clicked, deleted elsewhere and drawn."""

import app_path
import os
import tempfile

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["KUMA_LANG"] = "ko"
os.environ["KUMA_STRATA_ROOT"] = temp.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from unittest.mock import patch

import monitor
from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QListWidgetItem

root = Path(temp.name).resolve()
ini = QSettings(str(root / "prefs.ini"), QSettings.IniFormat)
patch.object(monitor, "prefs", lambda: ini).start()  # Never the real settings.
import studio

app = QApplication([])
app.setStyleSheet(studio.STYLE)
studio.APP = root / "app"
studio.APP.mkdir()
out = root / "out"
out.mkdir()
files = []
for i in range(60):  # Number 0 is the newest. Every third one is wide.
    picture = QImage(*((120, 80) if i % 3 == 2 else (80, 120)), QImage.Format_RGB32)
    picture.fill(QColor("red"))
    f = out / f"{100 - i}.png"
    picture.save(str(f))
    f.with_suffix(".txt").write_text(f"picture {i}\nSeed {1000 + i}\n80 x 120\nAnime=True\nnone", "utf8")
    f.with_suffix(".model").write_text("Fake", "utf8")
    os.utime(f, (1_700_000_000 - i * 60,) * 2)
    files.append(f)

w = studio.Studio()
w.outputFolder = out
w.resize(1200, 800)
w.show()
w.mode(1)
w.artModel.addItem("Fake", dict(kind="image", name="Fake", path="x", turbo=False))
bar = w.gallery.verticalScrollBar()


def number(path):
    return files.index(Path(path))


def marked():
    return [number(x.data(Qt.UserRole)) for x in w.gallery.selectedItems()]


def seen():
    return number(w.lastimg or w.preview)


def listed():
    return [number(w.gallery.item(i).data(Qt.UserRole)) for i in range(w.gallery.count())]


def click(row):
    at = w.gallery.visualItemRect(w.gallery.item(row)).center().y()
    QTest.mouseClick(w.gallery.viewport(), Qt.LeftButton, pos=QPoint(20, at))
    QTest.qWait(20)


assert listed() == list(range(40)) and marked() == [0] and seen() == 0
click(2)
assert marked() == [2] and seen() == 2

# An image too old for the list: nothing is marked, and any row can be clicked, the first one too.
for _ in range(2):
    old = QListWidgetItem()
    old.setData(Qt.UserRole, str(files[50]))
    w.reuse(old)
    assert seen() == 50 and marked() == []
    w.refresh_gallery()
    assert seen() == 50 and marked() == []
    w.gallery.clearFocus()
    w.gallery.setFocus(Qt.TabFocusReason)
    assert seen() == 50
    w.seed.setValue(7)
    w.load_settings()  # Of the image in view.
    assert w.seed.value() == 1050 and w.input.toPlainText() == "picture 50"
    with patch.object(w, "delete_image") as gone:
        w.delete_selected_image()
    assert not gone.called
    click(0)
    assert seen() == 0 and marked() == [0]

# The list stays where the user scrolled to, and goes to a new image.
bar.setValue(bar.maximum())
at = bar.value()
assert at > 5
w.refresh_gallery()
assert bar.value() == at and seen() == 0
click(w.gallery.count() - 1)
assert seen() == 39
bar.setValue(10)
w.refresh_gallery()
assert bar.value() == 10 and marked() == [39]
w.lastimg = files[0]
w.refresh_gallery()
assert bar.value() == 0 and marked() == [0]

# Deleted outside the app: gone when the window is used again, or when clicked.
click(3)
files[3].unlink()
files[30].unlink()
app.sendEvent(w, QEvent(QEvent.ActivationChange))
with patch.object(w, "isActiveWindow", return_value=True):
    w.changeEvent(QEvent(QEvent.ActivationChange))
QTest.qWait(20)
assert listed()[:5] == [0, 1, 2, 4, 5] and 30 not in listed() and w.gallery.count() == 40
assert seen() == 4 and marked() == [4] and "뺐습니다" in w.status.text()
files[1].unlink()
click(1)
assert 1 not in listed() and seen() == 4 and marked() == [4]

# Small pictures: the same size for tall and wide ones, and not tinted when chosen.
while w.thumbTimer.isActive():
    app.processEvents()
for row in range(3):
    icon = w.gallery.item(row).icon()
    for mode in (QIcon.Normal, QIcon.Selected):
        drawn = icon.pixmap(QSize(55, 55), 1.0, mode).toImage()
        assert drawn.width() == drawn.height() == 55 and drawn.pixelColor(27, 27) == QColor("red")
heights = {w.gallery.visualItemRect(w.gallery.item(i)).height() for i in range(6)}
assert len(heights) == 1

# Everything deleted leaves an empty view.
for f in files:
    f.unlink(missing_ok=True)
w.drop_missing()
assert not w.gallery.count() and w.lastimg is None and w.canvas.text()
w.close()
print("RECENT IMAGES OK")
