"""Reopen independent disposable account files in fresh Y3 Lua54 interpreter processes."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]


def worker(args):
    os.chdir(PROJECT)
    lib = ctypes.CDLL(str(args.dll.resolve()))
    pointer = ctypes.c_void_p
    lib.luaL_newstate.restype = pointer
    lib.luaL_openlibs.argtypes = [pointer]
    lib.luaL_loadstring.argtypes = [pointer, ctypes.c_char_p]
    lib.lua_pcallk.argtypes = [pointer, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_longlong, pointer]
    lib.lua_tolstring.argtypes = [pointer, ctypes.c_int, pointer]
    lib.lua_tolstring.restype = ctypes.c_char_p
    lib.lua_close.argtypes = [pointer]
    vm = lib.luaL_newstate()
    lib.luaL_openlibs(vm)
    source = ("function require(n) if package.loaded[n] then return package.loaded[n] end "
              "local f=n:gsub('%.','/');local v=assert(loadfile('maps/EntryMap/script/'..f..'.lua'))();"
              "package.loaded[n]=v;return v end\n"
              f"stage_name={json.dumps(args.worker)}\nreceipt_match={json.dumps(args.match)}\n"
              f"seal_bonus={'true' if args.seal else 'false'}\n"
              f"archive_directory={json.dumps(args.store.as_posix())}\n")
    source += (HERE / "跨进程磁盘回归.lua").read_text(encoding="utf8")
    try:
        error = lib.luaL_loadstring(vm, source.encode()) or lib.lua_pcallk(vm, 0, 1, 0, 0, None)
        raw = lib.lua_tolstring(vm, -1, None).decode()
        if error:
            raise RuntimeError(raw)
        value = json.loads(raw)
        print(json.dumps(dict(pid=os.getpid(), stage=args.worker, **value)))
    finally:
        lib.lua_close(vm)


def run(args):
    report = {"环境": "独立进程加载 Y3 lua54.dll；独立文件替代玩家云存档；无 Y3 联机房", "用例": []}
    with tempfile.TemporaryDirectory(prefix="mifa-rejoin-") as directory:
        for seal in (False, True):
            match = uuid.uuid4().hex + ".r1"
            total = 140 if seal else 40
            previous = 40 if seal else 0
            revision = 2 if seal else 1
            stages = []
            for mode in ("writer", "solo", "stop_before_ack", "replay", "repeat"):
                command = [sys.executable, "-B", "-X", "utf8", str(__file__), "--dll", str(args.dll),
                           "--worker", mode, "--match", match, "--store", directory]
                if seal:
                    command.append("--seal")
                process = subprocess.run(command, check=True, capture_output=True, encoding="utf8")
                row = json.loads(process.stdout)
                claimant = row["accounts"]["202"]
                if mode in ("writer", "solo"):
                    assert (claimant["balance"], claimant["revision"]) == (previous, revision - 1)
                    if mode == "solo":
                        assert claimant["status"] == "awaiting_witness"
                else:
                    assert (claimant["balance"], claimant["revision"]) == (total, revision)
                if mode == "stop_before_ack":
                    assert row["ack_messages"] == 1 and any("code=submitted" in s for s in row["log"])
                if mode == "replay":
                    assert any("code=already_present" in s for s in row["log"])
                if mode == "repeat":
                    assert not row["ack_messages"] and not any("action=recover" in s for s in row["log"])
                row["账本SHA256"] = {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in Path(directory).glob("*.json")
                }
                stages.append(row)
            assert stages[0]["账本SHA256"]["202.json"] == stages[1]["账本SHA256"]["202.json"]
            assert stages[-1]["账本SHA256"] == stages[-2]["账本SHA256"]
            report["用例"].append({"封像": seal, "对局": match, "步骤": stages})
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"2 cases, 10 process launches, balances 40 -> 140, revisions 1 -> 2. {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=HERE / "跨进程磁盘回归.json")
    parser.add_argument("--worker", choices=["writer", "solo", "stop_before_ack", "replay", "repeat"])
    parser.add_argument("--store", type=Path)
    parser.add_argument("--match")
    parser.add_argument("--seal", action="store_true")
    options = parser.parse_args()
    if options.worker:
        worker(options)
    else:
        run(options)
