"""Local BASALT pack validation and OpenAI-compatible server startup."""
import json
from pathlib import Path
from lang import tr
import re
import subprocess


# The --kv formats each kind of pack can run with. The first is the automatic choice.
KV = {"": ("int8", "fp16"), "qwen4exp": ("int8", "fp16"), "gemma4": ("fp8", "fp16"), "mistral5": ("fp8", "int8")}


def version(folder):
    # Compare numbers, not text: v0.12.0 is newer than v0.8.0.
    return [int(n) for n in re.findall(r"\d+", folder.name.removesuffix("-windows-x64"))]


def title(folder):
    """dolmen-v1.0.1-windows-x64 is shown as Dolmen 1.0.1."""
    m = re.fullmatch(r"(basalt|dolmen|kimberlite)-v([\d.]+)(?:-(.+))?-windows-x64", folder.name)
    if not m:
        return "Basalt"
    return f"{m[1].capitalize()} {m[2]}" + (f" ({m[3]})" if m[3] else "")


def engines(root):
    """The complete engines, the automatic choice first: Dolmen (its first version was called Kimberlite), then the newest Basalt."""
    base = Path(root) / "basalt"
    found = [base]
    for kind in ("dolmen", "kimberlite", "basalt"):
        found += sorted(base.glob(kind + "-*-windows-x64"), key=version, reverse=True)
    return [folder for folder in found if all((folder / f).is_file() for f in (
        "bin/basalt.exe", "tools/model_file.py", ".venv/Scripts/python.exe"))]


def installation(root, name=""):
    """The engine of this folder name, or the automatic choice when it is not there (any more)."""
    found = engines(root)
    if not found:
        raise ValueError(tr("BASALT 엔진이 없습니다. 설치 폴더와 Python 환경을 확인하세요."))
    return next((folder for folder in found if folder.name == name), found[0])


def engine_name(root, entry):
    try:
        return title(installation(root, entry.get("basalt_engine", "")))
    except ValueError:
        return "Basalt"


def inspect_pack(root, path):
    # Use the release's own parser. Do not import from the selected model directory.
    folder = installation(root)
    check = """
import json, sys
sys.path.insert(0, sys.argv[1])
from tools.model_file import ModelFile
model = ModelFile(sys.argv[2])
if 'meta' not in model.names() or model.section('meta')[1] > 64 * 1024**2:
    raise ValueError('Invalid BASALT metadata')
meta = json.loads(model.read('meta'))
if meta.get('format') != 'basalt':
    raise ValueError('Invalid BASALT pack')
print(json.dumps({'vision': 'vision/mmproj' in model.names(), 'bytes': model.total_bytes, 'arch': meta.get('arch', '')}))
"""
    try:
        result = subprocess.run(
            [str(folder / ".venv/Scripts/python.exe"), "-I", "-X", "utf8", "-c", check,
             str(folder), str(path)], cwd=folder, capture_output=True, text=True, encoding="utf8",
            errors="replace", timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as error:
        raise ValueError(tr("BASALT 모델 확인 시간 초과")) from error
    if result.returncode:
        raise ValueError("BASALT · " + (result.stderr.strip().splitlines() or ["Invalid pack"])[-1])
    return json.loads(result.stdout)


def command(root, entry, vision=False):
    folder = installation(root, entry.get("basalt_engine", ""))
    # Older catalog records do not include the pack architecture.
    arch = entry["arch"] if "arch" in entry else inspect_pack(root, entry["path"])["arch"]
    kv = entry.get("basalt_kv")
    # A format this pack cannot run with would stop the engine at its start.
    formats = KV.get(arch, ())
    if formats and kv not in formats:
        kv = formats[0]
    args = [str(folder / "bin/basalt.exe"), "serve", "--model", str(Path(entry["path"]).resolve()),
            "--alias", "kuma-basalt", "--host", "127.0.0.1", "--port", "8080", "--gpu", "0",
            *(["--kv", kv] if formats else []), "--max-context", str(entry["context"])]
    # Dolmen copies known text faster with wider windows. Basalt's releases keep their defaults.
    rows = {"": "32", "qwen4exp": "32", "gemma4": "16"}.get(arch)
    if rows and ("-kuma." in folder.name or folder.name.startswith(("dolmen-", "kimberlite-"))):
        args.extend(["--spec", rows])
    if vision:
        if not entry.get("vision"):
            raise ValueError(tr("이 모델에는 이미지 입력이 설정되지 않았습니다."))
        args.extend(["--vision", "dynamic"])
    return args, folder


def ready(row):
    if row.get("owned_by") != "basalt" or row.get("id") != "kuma-basalt":
        return False
    status = row.get("status") or {}
    if status.get("value") in ("failed", "error"):
        raise RuntimeError(status.get("error") or tr("BASALT 모델 로드 실패"))
    return status.get("value") == "loaded"
