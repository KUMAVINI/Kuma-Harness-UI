"""Ask GitHub once a day whether a newer release is out, and install it when the user says so."""

import json
import os
import re
import shutil
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from lang import CODE, tr

VERSION = "1.3"  # Raise it before each release.
PAGE = "https://github.com/KUMAVINI/Kuma-Harness-UI/releases"
LATEST = "https://api.github.com/repos/KUMAVINI/Kuma-Harness-UI/releases/latest"
FILES = "https://github.com/KUMAVINI/"  # A ZIP from anywhere else is not installed.
DAY = 86400
APP = Path(__file__).resolve().parent.parent


def number(tag):
    """V1.2 -> (1, 2). Empty when it is not a version."""
    found = re.fullmatch(r"\s*[vV]?(\d+(?:\.\d+){0,3})\s*", str(tag or ""))
    parts = [int(x) for x in found[1].split(".")] if found else []
    while parts and not parts[-1]:
        parts.pop()  # 1.3.0 is 1.3.
    return tuple(parts)


def newer(tag):
    return number(tag) > number(VERSION)


def ask():
    request = urllib.request.Request(LATEST, headers={"User-Agent": "kuma-harness"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        found = json.loads(answer.read(1_000_000))
    if not number(found.get("tag_name")):
        raise ValueError("no version")
    return found


def latest():
    return str(ask()["tag_name"]).strip()


def release():
    """The newest release: tag, text, and its ZIP, or no file when none can be checked."""
    found, file = ask(), None
    for x in found.get("assets") or []:
        name, url, digest = (str(x.get(k) or "") for k in ("name", "browser_download_url", "digest"))
        if (
            re.fullmatch(r"(?i)kuma-harness.*\.zip", name)
            and url.startswith(FILES)
            and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
            and 0 < int(x.get("size") or 0) < 1 << 28
        ):
            file = dict(url=url, size=int(x["size"]), sha256=digest[7:])
            break
    return dict(tag=str(found["tag_name"]).strip(), text=str(found.get("body") or "")[:20000], file=file)


def home():
    """The install folder this copy may update, or None. A copy run from source is never overwritten."""
    folder = APP.parent
    if not (folder / ".kuma-install").is_file() or (APP / ".git").exists():
        return None
    return folder if Path(sys.executable).resolve().parent == folder / "python" else None


def unpack(archive, folder, tag):
    """Unpack a release and return its folder, if it is that version and can install itself."""
    shutil.rmtree(folder, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        if sum(x.file_size for x in z.infolist()) < 1 << 30:
            z.extractall(folder)
    for top in [folder, *folder.glob("*/")]:
        code = top / "src/updates.py"
        if (top / "setup/update.ps1").is_file() and (top / "setup/install.ps1").is_file() and code.is_file():
            found = re.search(r'^VERSION = "([\d.]+)"', code.read_text("utf8"), re.M)
            if found and number(found[1]) == number(tag):
                return top
    raise RuntimeError(tr("이 버전은 앱에서 설치할 수 없습니다. 받는 페이지에서 ZIP을 받아 주세요."))


def prepare(found, folder, cancel, report):
    """Download and check a release. Returns the command that installs it once the app has closed."""
    from model_store import fetch

    cache = folder / "cache"
    if shutil.disk_usage(folder).free < 3 << 30:
        raise RuntimeError(tr("디스크 공간이 부족합니다."))
    archive = cache / "update.zip"
    size = found["file"]["size"]
    fetch(found["file"], archive, cancel, lambda have, _: report(str(have * 100 // size)))
    top = unpack(archive, cache / "update", found["tag"])
    archive.unlink()
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [
        str(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(top / "setup/update.ps1"),
        "-Destination", str(folder), "-After", str(os.getpid()), "-Language", CODE,
    ]  # fmt: skip


def enabled():
    from monitor import prefs

    return str(prefs().value("update/check", True)).lower() != "false"


def show(w, tag):
    """The button above the settings, only while there is something newer."""
    w.updateButton.setVisible(newer(tag))
    if newer(tag):
        name = ".".join(map(str, number(tag)))
        w.updateButton.setText(tr("  새 버전 {0}", name))
        w.updateButton.setToolTip(
            tr("지금 버전 {0} · 누르면 바뀐 점을 보고 업데이트합니다.", VERSION) if home()
            else tr("지금 버전 {0} · 누르면 받는 페이지를 엽니다.", VERSION)
        )


def open_page():
    QDesktopServices.openUrl(QUrl(PAGE + "/latest"))


def open_update(w):
    if not home():
        return open_page()
    from update_ui import UpdateDialog

    dialog = UpdateDialog(w)
    if dialog.exec():
        from monitor import prefs

        prefs().setValue("update/from", VERSION)
        w.restart = dialog.command
        w.close()


def check(w, done=None):
    """Ask now, off the interface thread. done(tag, error) runs on it."""
    from mcp_ui import Job
    from monitor import prefs

    def finished(tag, error):
        if not error:
            prefs().setValue("update/latest", tag)
            prefs().setValue("update/time", int(time.time()))
            show(w, tag)
        if done:
            done(tag, error)

    w.updateJob = Job(w)  # Kept until the answer arrives.
    w.updateJob.done.connect(finished)
    w.updateJob.run(lambda _: latest())


def at_start(w):
    from monitor import prefs

    before = prefs().value("update/from", "")
    if before:
        prefs().remove("update/from")
        if number(VERSION) > number(before):
            w.status.setText(tr("업데이트했습니다 · 지금 버전 {0}", VERSION))
    look(w)
    timer = QTimer(w)  # The app may stay open for days.
    timer.timeout.connect(lambda: look(w))
    timer.start(3_600_000)


def look(w):
    """Show what is known, and ask again after a day."""
    from monitor import prefs

    if not enabled():
        return
    show(w, prefs().value("update/latest", ""))
    try:
        last = int(prefs().value("update/time", 0))
    except (TypeError, ValueError):
        last = 0
    if not 0 <= time.time() - last < DAY:
        check(w)
