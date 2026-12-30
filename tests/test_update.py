"""The update button: asking GitHub, checking the ZIP, and installing after the app has closed."""

import app_path
import hashlib
import os
import shutil
import subprocess as sp
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["KUMA_LANG"] = "ko"
os.environ["KUMA_STRATA_ROOT"] = temp.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

app = QApplication([])
root = Path(temp.name)

import monitor
import studio
import updates
from update_ui import UpdateDialog

config = QSettings(str(root / "prefs.ini"), QSettings.IniFormat)
patch.object(monitor, "prefs", return_value=config).start()
studio.APP = root / "app"
studio.APP.mkdir()
setup = Path(updates.__file__).resolve().parent.parent / "setup"


def until(ready):
    for _ in range(500):
        app.processEvents()
        if ready():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


# --- An install as Install.cmd leaves it. A copy run from source never updates itself.
dest = root / "my install"
(dest / "python").mkdir(parents=True)
(dest / "Harness/src").mkdir(parents=True)
(dest / "cache").mkdir()
(dest / ".kuma-install").write_text("kuma-harness")
assert updates.home() is None or not (updates.APP / ".git").exists()
patch.object(updates, "APP", dest / "Harness").start()
assert updates.home() is None  # Another Python runs it.
patch.object(sys, "executable", str(dest / "python/pythonw.exe")).start()
assert updates.home() == dest
(dest / "Harness/.git").mkdir()
assert updates.home() is None
(dest / "Harness/.git").rmdir()


# --- Releases.
def pack(name, version, script=True):
    path = root / name
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("kuma/src/updates.py", f'VERSION = "{version}"  # Raise it.\n')
        z.writestr("kuma/setup/install.ps1", "exit 0")
        if script:
            z.writestr("kuma/setup/update.ps1", "exit 0")
    return path


good = pack("good.zip", "9.1")
digest = "sha256:" + hashlib.sha256(good.read_bytes()).hexdigest()
asset = dict(
    name="kuma-harness-v9.1.zip", size=good.stat().st_size, digest=digest,
    browser_download_url="https://github.com/KUMAVINI/x/releases/download/v9.1/kuma-harness-v9.1.zip",
)  # fmt: skip


def answer(**change):
    return dict(tag_name="V9.1", body="# 바뀐 점\n- 하나", assets=[{**asset, **change}])


with patch.object(updates, "ask", return_value=answer()):
    found = updates.release()
    assert updates.latest() == found["tag"] == "V9.1" and found["file"]["sha256"] == digest[7:]
for bad in (
    dict(digest=None), dict(digest="sha256:12"), dict(size=0), dict(name="source.zip"),
    dict(browser_download_url="https://example.com/kuma-harness-v9.1.zip"),
):  # fmt: skip
    with patch.object(updates, "ask", return_value=answer(**bad)):
        assert updates.release()["file"] is None, bad
with patch.object(updates, "ask", return_value=dict(tag_name="V9.1")):
    assert updates.release() == dict(tag="V9.1", text="", file=None)


def local(path):
    data = path.read_bytes()
    return dict(url=path.as_uri(), size=len(data), sha256=hashlib.sha256(data).hexdigest())


# --- Only a ZIP that is this version and can install itself.
assert updates.unpack(good, root / "out", "v9.1.0").name == "kuma"
for path in (pack("old.zip", "9.0"), pack("bare.zip", "9.1", script=False)):
    try:
        updates.unpack(path, root / "out", "V9.1")
    except RuntimeError as e:
        assert "ZIP" in str(e)
    else:
        raise AssertionError(path)

# --- The window.
w = studio.Studio()
w.show()
with patch.object(updates, "release", return_value=dict(found, file=None)):
    d = UpdateDialog(w)
    until(lambda: d.found)
    assert not d.go.isEnabled() and "ZIP" in d.note.text() and "하나" in d.text.toPlainText()
    d.reject()
with patch.object(updates, "release", side_effect=OSError("offline")):
    d = UpdateDialog(w)
    until(lambda: "인터넷" in d.note.text())
    assert not d.go.isEnabled()
    d.reject()
ready = dict(found, file=local(good))
with patch.object(updates, "release", return_value=ready):
    d = UpdateDialog(w)
    until(lambda: d.found)
    assert "9.1" in d.title.text() and d.go.isEnabled()
    w.waiting.append(object())  # Not while something is going on.
    d.go.click()
    assert "지금은 업데이트할 수 없습니다" in d.note.text() and d.command is None and d.go.isEnabled()
    w.waiting.clear()
    d.found = dict(ready, file=dict(ready["file"], sha256="0" * 64))  # Not the file GitHub described.
    d.go.click()
    until(d.go.isEnabled)
    assert d.command is None and not (dest / "cache/update.zip").exists()
    d.reject()

    with patch.object(updates, "home", return_value=None), patch.object(updates, "open_page") as page:
        updates.open_update(w)  # From source: the page, as before.
        assert page.called and not w.restart

    def press():
        d = app.activeModalWidget()
        if d and d.found:
            d.go.click()
        else:
            QTimer.singleShot(20, press)

    QTimer.singleShot(20, press)
    updates.open_update(w)
    until(lambda: not w.isVisible())
command = w.restart
assert command[command.index("-Destination") + 1] == str(dest) and command[command.index("-Language") + 1] == "ko"
assert command[command.index("-After") + 1] == str(os.getpid())
assert Path(command[command.index("-File") + 1]) == dest / "cache/update/kuma/setup/update.ps1"
assert not (dest / "cache/update.zip").exists() and config.value("update/from") == updates.VERSION

# --- After the start: one line that it worked, and a look every hour.
w = studio.Studio()
with patch.object(updates, "VERSION", "9.1"), patch.object(updates, "check") as check:
    updates.at_start(w)
    assert "9.1" in w.status.text() and not config.contains("update/from") and check.call_count == 1
    config.setValue("update/time", int(time.time()))
    updates.look(w)
    assert check.call_count == 1
w.close()

# --- The script that installs, with a stand-in for the installer and for Python.
stub = root / "stub.cs"
stub.write_text(
    'class P { static void Main(string[] a) { System.IO.File.AppendAllText('
    'System.IO.Path.Combine(System.AppDomain.CurrentDomain.BaseDirectory, "started.txt"), string.Join("|", a) + "\\n"); } }'
)
shell = command[0]
sp.run([shell, "-NoProfile", "-Command", f"Add-Type -Path '{stub}' -OutputAssembly '{dest / 'python/pythonw.exe'}' -OutputType WindowsApplication"], check=True)  # fmt: skip
new = dest / "cache/update/kuma"
(new / "setup/update.ps1").write_bytes((setup / "update.ps1").read_bytes())
(new / "setup/install.ps1").write_text(
    "param([string]$Destination, [switch]$NoShortcut, [switch]$Update)\n"
    "if (-not $Update -or -not $NoShortcut) { throw 'switches' }\n"
    "Write-Host 'Preparing'\n"
    "Set-Content -LiteralPath (Join-Path $Destination 'Harness\\studio.py') 'new'\n"
    "Set-Content -LiteralPath (Join-Path $Destination 'Harness\\src\\a.py') 'new'\n"
    "if (Test-Path (Join-Path $Destination 'fail')) { throw 'no luck' }\n"
)
code, started = dest / "Harness", dest / "python/started.txt"


def install():
    """Run it while another process stands in for the app that is closing."""
    (code / "studio.py").write_text("old")
    (code / "src/a.py").write_text("old")
    (code / "session.json").write_text("mine")
    started.unlink(missing_ok=True)
    closing = sp.Popen([sys._base_executable, "-c", "import time; time.sleep(30)"])
    line = list(command)
    line[line.index("-After") + 1] = str(closing.pid)
    run = sp.Popen([*line, "-Silent"], creationflags=sp.CREATE_NO_WINDOW)
    time.sleep(1.5)
    assert run.poll() is None and (code / "studio.py").read_text() == "old"  # Waits for it.
    closing.kill()
    closing.wait()
    result = run.wait(60)
    until(started.is_file)
    assert started.read_text().strip() == f"-X|utf8|{code / 'studio.py'}"
    assert (code / "session.json").read_text() == "mine" and not (dest / "cache/before-update").exists()
    return result, (code / "studio.py").read_text().strip(), (code / "src/a.py").read_text().strip()


saved = root / "saved"
new.parent.rename(saved)
for fail, expected in ((False, (0, "new", "new")), (True, (1, "old", "old"))):
    shutil.copytree(saved, new.parent)
    if fail:
        (dest / "fail").touch()
    got = install()
    assert got == expected, got
    assert not new.parent.exists()  # Cleans up after itself.
assert "no luck" in (dest / "cache/update.log.err").read_text("utf8", "replace")
print("update OK")
