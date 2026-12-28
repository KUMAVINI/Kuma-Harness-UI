"""Faults found in the image studio, each with made-up files and no real engine."""

import app_path
import os
import tempfile

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["KUMA_LANG"] = "ko"  # These checks look for the Korean text.
os.environ["KUMA_STRATA_ROOT"] = temp.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import io
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

root = Path(temp.name).resolve()
krea = root / "Image/krea2"
krea.mkdir(parents=True)
MINE = "krea2_general_edit_v2_r128.safetensors"
(krea / MINE).touch()  # Not the one that comes with the download.
(root / "control").mkdir()
(root / "control/strata.py").write_text("")
(root / "compact.json").write_text('{"args": [], "arch": "qwen4exp"}')

import monitor
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

ini = QSettings(str(root / "prefs.ini"), QSettings.IniFormat)
patch.object(monitor, "prefs", lambda: ini).start()  # Never the real settings.

import image_picker
import studio
from image_extras import UPSCALERS
from image_server import split
from mcp_ui import Job

app = QApplication([])
studio.APP = root / "app"
studio.APP.mkdir()
out = Path(studio.OUT)
assert out.is_relative_to(root)
out.mkdir(parents=True, exist_ok=True)
runs = []
upscaling = [0]  # What the upscaler returns.


def blank(width=64, height=48, color="teal"):
    img = QImage(width, height, QImage.Format_RGB32)
    img.fill(QColor(color))
    return img


class Engine:
    def __init__(self, args, **_):
        runs.append(args)
        self.returncode = upscaling[0] if "upscale" in args else 0
        if "dgl" in args:
            blank().save(value(args, "output_path"))
        elif not self.returncode:
            blank().save(args[args.index("-o") + 1])

    def poll(self):
        return self.returncode


def value(args, name):
    return next(x.split("=", 1)[1] for x in args if x.startswith(name + "="))


def wait(w):
    end = time.time() + 20
    while w.busy and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    assert not w.busy, "the window did not finish"


def ask(w, text):
    w.input.setPlainText(text)
    w.start()
    wait(w)


def listed(w):
    return [Path(w.gallery.item(i).data(Qt.UserRole)).name for i in range(w.gallery.count())]


def lora(name, key):
    head = json.dumps({key: dict(dtype="U8", shape=[1], data_offsets=[0, 1])}).encode()
    path = root / "Image/loras" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(len(head).to_bytes(8, "little") + head + b"0")


with patch.object(studio, "models", lambda: ""), patch.object(studio.sp, "Popen", Engine):
    w = studio.Studio()
    x = w.extras
    w.translate.setChecked(False)
    for name, more in (("WAI", {}), ("Qwen", {"qwen": True}), ("Krea 2", {"krea": True})):
        w.artModel.addItem(name, dict(turbo=False, name=name, path=name, **more))
    w.mode(1)
    w.artModel.setCurrentText("Krea 2")

    # Only edit LoRAs that are installed are offered, and chat and workflows use them too.
    assert [w.editLora.itemData(i) for i in range(w.editLora.count())] == [MINE]
    entry, stop = w.artModel.currentData(), threading.Event()
    w.draw(entry, "make it red", ["64", "64"], 1, "", blank(), out / "drawn.png", stop)
    assert value(runs[-1], "lora_path").endswith(MINE)
    w.draw(entry, "a fox", ["64", "64"], 1, "", None, out / "drawn.png", stop)
    assert "dgl" not in runs[-1]
    (out / "drawn.png").unlink()

    # Following pictures makes one image; a number set before must not lose it.
    photo = root / "robot.png"
    blank(color="red").save(str(photo))
    x.count.setValue(3)
    with patch.object(studio.QFileDialog, "getOpenFileNames", return_value=([str(photo)], "")):
        w.add_ref()
    assert x.countRow.isHidden() and x.loraBox.isHidden()
    ask(w, "the robot in a forest")
    made = w.lastimg
    assert made and made.is_file(), w.status.text()
    assert json.loads(made.with_suffix(".edit").read_text("utf8")) == {"lora": MINE, "refs": [str(photo)]}
    assert not made.with_suffix(".more").exists()  # None of the options were used.
    w.drop_ref(0)
    assert not x.countRow.isHidden() and not w.refs
    # Loading its settings brings the pictures back, or says that one is gone.
    w.reuse(w.gallery.item(0))
    assert [p for _, p in w.refs] == [str(photo)] and "불러왔습니다" in w.status.text()
    photo.unlink()
    w.reuse(w.gallery.item(0))
    assert not w.refs and "찾지 못했습니다" in w.status.text()
    # An image changed from chat keeps no LoRA name.
    made.with_suffix(".edit").write_text(json.dumps({"source": str(made), "strength": 0.75}), "utf8")
    w.reuse(w.gallery.item(0))
    assert w.base is not None and "None" not in w.status.text() and "LoRA" not in w.status.text()
    w.clear_base()

    # What an edit still needs is named when it fails.
    assert w.set_base(blank())
    with patch.object(w, "paint", lambda *a: False):
        ask(w, "make it blue")
    assert studio.KREA_FILES["vision_path"] in w.status.text() and MINE not in w.status.text()
    w.clear_base()

    # The recent list goes by time, whatever the files are called.
    old = time.time() - 9000
    for i in range(45):
        f = out / f"photo-{i:02}-x2.png"
        blank().save(str(f))
        f.with_suffix(".txt").write_text("", "utf8")
        os.utime(f, (old + i, old + i))
    w.refresh_gallery()
    assert w.gallery.count() == 40 and listed(w)[:2] == [made.name, "photo-44-x2.png"]
    # Its pictures come one by one, and are not read again for the next one made.
    reads = []
    real = image_picker.thumb
    with patch.object(image_picker, "thumb", lambda *a: reads.append(a) or real(*a)):
        for _ in range(3):
            w.refresh_gallery()
            while w.thumbTimer.isActive():
                app.processEvents()
    assert len(reads) <= 40 and len(w.thumbs) == 40
    assert not any(w.gallery.item(i).icon().isNull() for i in range(40))
    # Resizing the window does not read the image again.
    w.lastimg = made
    w.showpic()
    kept = w.canvasPicture[1]
    w.showpic()
    assert w.canvasPicture[1] is kept and not w.canvas.pixmap().isNull()

    # Enlarging waits for a video, and an image is listed although enlarging it failed.
    w.artModel.setCurrentText("WAI")
    x.upscalers.mkdir()
    for f in UPSCALERS.values():
        (x.upscalers / f).touch()
    w.seed.setValue(-1)  # Loading settings above fixed it.
    count = len(runs)
    w.videos.process = object()
    x.enlarge_shown()
    w.videos.process = None
    assert not w.busy and len(runs) == count and "영상" in w.status.text()
    x.upscale.setCurrentIndex(x.upscale.findData(2))
    upscaling[0] = 1
    ask(w, "a lake")
    upscaling[0] = 0
    assert "확대하지 못했습니다" in w.status.text()
    assert listed(w)[0] not in (made.name, "photo-44-x2.png")
    x.upscale.setCurrentIndex(0)

    # Enlarging the same image again keeps the one enlarged before.
    small = root / "cat.png"
    blank().save(str(small))
    model = x.upscalers / UPSCALERS["photo"]
    first = x.enlarge_file(small, 2, model)
    kept = first.read_bytes()
    second = x.enlarge_file(small, 2, model)
    assert [first.name, second.name] == ["cat-x2.png", "cat-x2-1.png"]
    assert first.read_bytes() == kept and QImage(str(second)).width() == 128

    # SDXL LoRAs are not offered for Qwen-Image.
    lora("pixel.safetensors", "lora_unet_input_blocks_7_1.lora_up")
    x.refresh()
    assert x.usable_loras() == ["pixel"] and x.guided()
    w.artModel.setCurrentText("Qwen")
    assert x.usable_loras() == [] and x.guided()
    assert UPSCALERS["photo"] in str(x.upscaler(w.artModel.currentData()))

    # Translating: no thinking, room for a long text, and the same words only once.
    sent = []

    def post(payload, _):
        sent.append(payload)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "a long scene"}}]}).encode())

    w.boot = lambda key, vision=False: None
    w.post = post
    w.memory.options["think"] = "auto"
    w.translate.setChecked(True)
    w.artModel.setCurrentText("Krea 2")
    text = "해 질 녘 호숫가의 통나무집과 창문의 따뜻한 불빛, " * 20
    for _ in range(2):
        ask(w, text)
        assert runs[-1][runs[-1].index("-p") + 1] == "a long scene", w.status.text()
    assert len(sent) == 1 and sent[0]["reasoning_effort"] == "none"
    assert sent[0]["max_tokens"] >= 2 * len(text.strip())
    ask(w, text + "눈이 온다")
    assert len(sent) == 2
    w.closing = True
    w.close()

# A LoRA is found by its whole name.
folder = root / "Image/loras"
for name in ("ink.a.safetensors", "ink.safetensors", "[Kuma] ink.safetensors"):
    (folder / name).touch()
for name in ("ink", "ink.a", "[Kuma] ink"):
    args = ["sd", "-m", "w", "-p", f"x <lora:{name}:1>", "-o", "o.png", "--lora-model-dir", str(folder)]
    assert split(args, folder)[1]["lora"][0]["path"] == name + ".safetensors"

# A window closed before its background work ends leaves no error behind.
problems, go = [], threading.Event()
with patch.object(threading, "excepthook", lambda e: problems.append(e.exc_value)):
    import shiboken6

    before = set(threading.enumerate())
    job = Job()
    job.run(lambda progress: go.wait(5))
    worker = (set(threading.enumerate()) - before).pop()
    shiboken6.delete(job)
    go.set()
    worker.join(5)
assert not problems, problems
print("image studio ok")
