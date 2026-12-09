"""Stage an isolated map, or explicitly run its single-process audio diagnostic."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
STAGE=HERE/"台架"/PROJECT.name
SOURCE=HERE/"mifa_sound_stop_probe.lua"
ENTRY=b"require 'y3'\nassert(arg.lua_mifa_sound_stop_probe=='yes')\nrequire('mifa_sound_stop_probe').start(arg.lua_mifa_run)\n"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    script=STAGE/"maps/EntryMap/script"
    if not STAGE.exists():
        ignored=shutil.ignore_patterns("验收记录","playtest_assets",".log",".git","__pycache__","*.pyc")
        shutil.copytree(PROJECT,STAGE,ignore=ignored)
        (script/"main.lua").write_bytes(ENTRY)
    if (script/"main.lua").read_bytes()!=ENTRY:
        raise ValueError("Existing stage has another entry point")
    shutil.copy2(SOURCE,script/SOURCE.name)
    log_name=Path("y3/util/log.lua")
    logger=(PROJECT/"maps/EntryMap/script"/log_name).read_text(encoding="utf-8")
    before="local run_log = arg and ("
    if logger.count(before)!=1:raise ValueError("Game's run-log gate changed")
    (script/log_name).write_text(logger.replace(before,before+"arg.lua_mifa_sound_stop_probe=='yes' or "),encoding="utf-8")
    (script/".log").mkdir(exist_ok=True)
    capture_path=PROJECT/"playtest_assets/capture_game_audio.py"
    original=capture_path.read_text(encoding="utf-8")
    changes=(
        ("    frames_written = discontinuities = peak = 0",
         "    anomalies = []\n    frames_written = discontinuities = peak = 0"),
        ("            if delta>RATE//100:",
         "            if abs(delta)>RATE//100 or flags.value & 5 or not qpc.value:\n"
         "                anomalies.append(dict(time=stamp-first_qpc, frames_before=frames_written, delta=delta,"
         " frames=n.value, flags=flags.value, qpc_from_device=bool(qpc.value)))\n"
         "            if delta>RATE//100:"),
        ("peak=peak, inserted_silent_gaps=discontinuities)",
         "peak=peak, inserted_silent_gaps=discontinuities, packet_anomalies=anomalies)"))
    for before,after in changes:
        if original.count(before)!=1:raise ValueError("Process-loopback capture source changed")
        original=original.replace(before,after)
    (STAGE.parent/"进程回录含包时钟.py").write_text(original,encoding="utf-8")
    return script


def launch(game):
    # The game's ordinary startup, job ownership, per-room result parsing and teardown come from the project.
    script=prepare()
    sys.path.insert(0,str(PROJECT/"playtest_assets"))
    import run_check
    exe=game/"Engine/Binaries/Win64/Game_x64h.exe"
    if not exe.is_file():
        raise ValueError("Choose the installed Y3 game directory")
    level,=(STAGE/"maps/EntryMap").glob("*.gmp")
    run=uuid.uuid4().hex
    room=script/".log"/run
    options=",".join(("type@editor_game","subtype@editor_game",f"editor_map_path@{STAGE}",
                      f"level_id@{level.stem}","release@true",f"lua_mifa_run@{run}",
                      "lua_mifa_sound_stop_probe@yes","lua_dummy@sp ce"))
    run_check.SUITES["soundstop"]=("SOUND_STOP_END","soundstop","")
    original=run_check.start_test
    capture=None
    def start(args,command):
        nonlocal capture
        job=original(args,command)
        try:
            recorder=STAGE.parent/"进程回录含包时钟.py"
            rc=dict(room=run,pid=job.root_pid,root_image=exe.name,sound=134299899,
                    source_sha256=sha(SOURCE),entry_sha256=sha(script/"main.lua"),
                    recorder_sha256=sha(recorder),original_recorder_sha256=sha(PROJECT/"playtest_assets/capture_game_audio.py"))
            (room/"进程录音绑定.json").write_text(json.dumps(rc,indent=2),encoding="utf-8")
            capture=subprocess.Popen([sys.executable,"-B",str(recorder),
                                      str(job.root_pid),str(room/"开牌音.wav"),"--stop",str(room/"stop-recording"),
                                      "--seconds","450"],creationflags=subprocess.CREATE_NO_WINDOW)
        except BaseException:
            job.close()
            raise
        return job
    run_check.start_test=start
    sys.argv=[sys.argv[0],"--exe",str(exe),"--log-dir",str(room),"--suite","soundstop","--players","1",
              "--","--dx11","--start=Python",f"--python-args={options}","--plugin-config=Plugins-PyQt"]
    print(f"Isolated sound room {room}",flush=True)
    # Share the normal project's serial test lock as well as the stage's own run lock.
    with run_check.one_run(PROJECT/"maps/EntryMap/script/.log"):
        try:
            game_result=run_check.main()
        finally:
            if capture:
                (room/"stop-recording").touch()
                rc=capture.wait(timeout=20)
        if game_result or not capture or rc:
            raise RuntimeError(f"Native diagnostic or audio recorder failed: room={room}")
    return room


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare-only",action="store_true")
    action.add_argument("--run",type=Path,metavar="GAME_DIRECTORY")
    args=parser.parse_args()
    print(prepare() if args.prepare_only else launch(args.run))
