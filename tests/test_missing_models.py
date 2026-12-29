"""A model whose file was deleted outside the app leaves the lists by itself."""

import app_path
import json
import os
import tempfile

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["KUMA_LANG"] = "ko"
os.environ["KUMA_STRATA_ROOT"] = temp.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from unittest.mock import patch

import studio
from library import Catalog, refresh_models
from PySide6.QtWidgets import QApplication, QLabel

root = Path(temp.name).resolve()
app = QApplication([])
studio.APP = root / "app"
studio.APP.mkdir()
unplugged = next(f"{x}:/" for x in "ZYXWVUTSRQP" if not Path(f"{x}:/").exists())


def entry(letter, name, path):
    return dict(id=letter * 32, kind="gguf", name=name, path=str(path), context=8192)


for name in ("one", "two", "three"):
    (root / (name + ".gguf")).write_bytes(b"x")
listed = [entry("a", "One", root / "one.gguf"), entry("b", "Two", root / "two.gguf"),
          entry("c", "Three", root / "three.gguf"), entry("d", "Usb", unplugged + "usb.gguf")]
file = studio.APP / "models.json"
file.write_text(json.dumps(listed), "utf8")


def names(box):
    return [box.itemText(i) for i in range(box.count())]


def saved():
    return sorted(e["name"] for e in json.loads(file.read_text("utf8")))


# Deleted while the app was closed. A drive that is not connected is not a deleted file.
(root / "one.gguf").unlink()
w = studio.Studio()
assert names(w.model) == ["Two", "Three", "Usb"]
w.model.setCurrentText("Three")

# Deleted while the app runs: gone once the model window opens, the choice stays.
(root / "two.gguf").unlink()
w.store.show(0)
assert names(w.model) == ["Three", "Usb"] and w.model.currentText() == "Three"
assert "Two" in w.status.text() and "One" not in w.status.text()
assert not {"One", "Two"} & {x.text() for x in w.store.dialog.library.findChildren(QLabel) if not x.isHidden() and x.parent()}

# Its settings are kept, and it is back when the file is.
w.catalog.set_context("c" * 32, 32768)
assert saved() == ["One", "Three", "Two", "Usb"]
(root / "one.gguf").write_bytes(b"x")
refresh_models(w)
assert names(w.model) == ["Three", "Usb", "One"] and w.catalog.items["a" * 32]["context"] == 8192

# A new model under the old name takes its place for good.
w.catalog.items["e" * 32] = entry("e", "Two", root / "three.gguf")
w.catalog.save()
assert saved() == ["One", "Three", "Two", "Usb"] and not w.catalog.away
del w.catalog.items["e" * 32]
w.catalog.save()

# Sending to a model that was just deleted asks for another one instead of failing.
w.catalog.fill(w)
w.model.setCurrentText("Three")
(root / "three.gguf").unlink()
w.input.setPlainText("hello")
with patch.object(w.model, "showPopup") as popup:
    w.start()
assert popup.called and names(w.model) == ["Usb", "One"] and w.model.currentIndex() < 0
assert w.input.toPlainText() == "hello" and not w.busy and not w.history

# Nothing changes while a reply is being written.
(root / "one.gguf").unlink()
w.busy = True
refresh_models(w)
assert names(w.model) == ["Usb", "One"]
w.busy = False
assert list(Catalog(studio.APP, root, studio.MODELS).items) == ["d" * 32]
print("MISSING MODELS OK")
