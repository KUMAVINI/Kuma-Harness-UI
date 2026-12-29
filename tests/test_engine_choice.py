"""Settings show which engine a .basalt model runs on, and let the user choose it."""

import app_path
import os
import tempfile

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["KUMA_LANG"] = "ko"
os.environ["KUMA_STRATA_ROOT"] = temp.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from types import SimpleNamespace

root = Path(temp.name)
for name in ("kimberlite-v1.0.0", "basalt-v0.12.0"):
    for file in ("bin/basalt.exe", "tools/model_file.py", ".venv/Scripts/python.exe"):
        path = root / "basalt" / (name + "-windows-x64") / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

import studio
from library import Catalog
from PySide6.QtWidgets import QApplication
from settings_ui import SettingsWindow

app = QApplication([])
studio.APP = root / "app"
studio.APP.mkdir()
w = studio.Studio()
BIG, SMALL = "a" * 32, "b" * 32
for key, name, arch in ((BIG, "Example 95B", "mistral5"), (SMALL, "Example 35B", "qwen4exp")):
    pack = root / (key + ".basalt")
    pack.touch()
    w.catalog.items[key] = dict(id=key, name=name, kind="basalt", path=str(pack), arch=arch,
                                context=65536, vision=False, bytes=1024)
w.catalog.save()
w.catalog.fill(w)
w.model.setCurrentIndex(w.model.findData(BIG))


def rows(box):
    return [(box.itemText(i), box.itemData(i)) for i in range(box.count())]


d = SettingsWindow(w, "model")
assert not d.basaltCard.isHidden() and d.strataCard.isHidden() and not d.dirty()
assert rows(d.basaltEngine) == [("자동 · Kimberlite 1.0.0", ""), ("Kimberlite 1.0.0", "kimberlite-v1.0.0-windows-x64"),
                                ("Basalt 0.12.0", "basalt-v0.12.0-windows-x64")]
assert d.engineNow.text().startswith("다음에 실행할 엔진: <b>Kimberlite 1.0.0</b>")
assert rows(d.basaltCache) == [("자동 · FP8", ""), ("FP8", "fp8"), ("INT8", "int8")]
d.memModel.setCurrentIndex(d.memModel.findData(SMALL))
assert rows(d.basaltCache) == [("자동 · INT8", ""), ("INT8", "int8"), ("FP16", "fp16")] and not d.dirty()
d.memModel.setCurrentIndex(d.memModel.findData(BIG))

# Chosen for one model only, kept in its record and used at the next start.
d.basaltEngine.setCurrentIndex(2)
assert d.dirty() and d.engineNow.text().startswith("다음에 실행할 엔진: <b>Basalt 0.12.0</b>")
assert d.apply_changes() and not d.dirty()
again = Catalog(studio.APP, root, studio.MODELS)
assert again.command(BIG)[1].name == "basalt-v0.12.0-windows-x64"
assert again.command(SMALL)[1].name == "kimberlite-v1.0.0-windows-x64"

# While the model is loaded, the name is that of the engine it was started with.
w.server, w.active, w.engineName = SimpleNamespace(poll=lambda: None), BIG, "Kimberlite 1.0.0"
d.show_engine()
assert d.engineNow.text().startswith("지금 실행 중: <b>Kimberlite 1.0.0</b>")
w.task_controls()
assert w.localState.text() == "모델 실행 중 · Kimberlite 1.0.0"
w.server, w.active = None, ""
print("ENGINE CHOICE OK")
