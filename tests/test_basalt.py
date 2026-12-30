"""Offline integration checks. No CUDA process or model downloads."""
import app_path
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import basalt_engine
from library import Catalog, inspect_model, supports_vision
from memory import context_size, thinking_fields


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    pack = root / "테스트 모델.basalt"
    pack.touch()
    with patch.object(basalt_engine, "inspect_pack", return_value={"vision":True, "bytes":1024, "arch":""}):
        entry = inspect_model(pack, root)
    key = entry["id"]
    c = Catalog(root, root, {})
    c.items[key] = entry
    c.save()
    c = Catalog(root, root, {})
    assert supports_vision(c, key) and context_size(c, key) == 8192
    assert thinking_fields(c,key,"off",True) == {"reasoning_effort":"none"}
    c.set_context(key,16384)
    with patch.object(basalt_engine,"installation",return_value=root):
        for vision in (False,True):
            cmd,cwd=c.command(key,vision=vision)
            assert ("--vision" in cmd)==vision
            assert cmd[cmd.index("--max-context")+1]=="16384"
            assert cmd[cmd.index("--model")+1]==str(pack)
            assert cmd[cmd.index("--host")+1]=="127.0.0.1"
            assert cmd[cmd.index("--port")+1]=="8080"
        assert cmd[cmd.index("--kv") + 1] == "int8"
        with patch.object(basalt_engine, "inspect_pack", return_value={"arch": "gemma4"}):
            legacy = {k: v for k, v in entry.items() if k != "arch"}
            gemma, _ = basalt_engine.command(root, legacy)
            assert gemma[gemma.index("--kv") + 1] == "fp8"
            explicit, _ = basalt_engine.command(root, dict(legacy, basalt_kv="fp16"))
            assert explicit[explicit.index("--kv") + 1] == "fp16"
    row=dict(owned_by="basalt",id="kuma-basalt")
    for value in ("starting","loading","unloaded","loaded"):
        assert basalt_engine.ready(dict(row,status={"value":value}))==(value=="loaded")
    try:
        basalt_engine.ready(dict(row,status={"value":"failed","error":"bad pack"}))
    except RuntimeError as exc:
        assert str(exc)=="bad pack"
    else:
        raise AssertionError("Failed load not detected")
    # The newest complete engine is used, by version number.
    for name in ("basalt-v0.8.0-windows-x64", "basalt-v0.12.0-windows-x64", "basalt-v0.13.0-windows-x64"):
        for file in ("bin/basalt.exe", "tools/model_file.py", ".venv/Scripts/python.exe"):
            if "0.13" in name and file.startswith(".venv"):
                continue
            path = root / "basalt" / name / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    assert basalt_engine.installation(root).name == "basalt-v0.12.0-windows-x64"
    assert "--spec" not in basalt_engine.command(root, dict(entry, arch=""))[0]
    # Our own build of the same version comes first and gets wider windows.
    own = root / "basalt" / "basalt-v0.12.0-kuma.1-windows-x64"
    for file in ("bin/basalt.exe", "tools/model_file.py", ".venv/Scripts/python.exe"):
        (own / file).parent.mkdir(parents=True, exist_ok=True)
        (own / file).touch()
    for arch, rows in (("", "32"), ("gemma4", "16"), ("other", None)):
        cmd, cwd = basalt_engine.command(root, dict(entry, arch=arch))
        assert cwd == own
        assert (cmd[cmd.index("--spec") + 1] if "--spec" in cmd else None) == rows
    # Dolmen is the automatic choice once it is there, also under its first name. A chosen engine stays chosen.
    for name in ("kimberlite-v1.0.0", "dolmen-v1.0.1"):
        ours = root / "basalt" / (name + "-windows-x64")
        for file in ("bin/basalt.exe", "tools/model_file.py", ".venv/Scripts/python.exe"):
            (ours / file).parent.mkdir(parents=True, exist_ok=True)
            (ours / file).touch()
        cmd, cwd = basalt_engine.command(root, dict(entry, arch=""))
        assert cwd == ours and cmd[cmd.index("--spec") + 1] == "32"
    assert [basalt_engine.title(x) for x in basalt_engine.engines(root)] == [
        "Dolmen 1.0.1", "Kimberlite 1.0.0", "Basalt 0.12.0 (kuma.1)", "Basalt 0.12.0", "Basalt 0.8.0"]
    official = dict(entry, arch="", basalt_engine="basalt-v0.12.0-windows-x64")
    cmd, cwd = basalt_engine.command(root, official)
    assert cwd.name == official["basalt_engine"] and "--spec" not in cmd
    assert basalt_engine.engine_name(root, official) == "Basalt 0.12.0"
    assert basalt_engine.command(root, dict(entry, arch="", basalt_engine="basalt-v9-windows-x64"))[1] == ours
    # Every pack gets a cache format its engine accepts; an unknown one gets the engine's own default.
    for arch, asked, used in (("mistral5", None, "fp8"), ("mistral5", "fp16", "fp8"), ("mistral5", "int8", "int8"),
                              ("", "fp8", "int8"), ("other", None, None)):
        cmd, _ = basalt_engine.command(root, dict(entry, arch=arch, basalt_kv=asked))
        assert (cmd[cmd.index("--kv") + 1] if "--kv" in cmd else None) == used
print("BASALT OK")
