"""Verify a local trial ZIP, launch its actual .cmd, and archive the ordinary camp receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from uuid import uuid4
from zipfile import ZipFile

WORKSPACE = Path(__file__).resolve().parents[1]



def check(package, output, project_name):
    domain = {"MifaExpeditionArena":"MP_001","FrostCourtKK":"MP_002"}[project_name]
    entry = "开始单人试玩.cmd"
    sys.path.insert(0, str(WORKSPACE / project_name / "playtest_assets"))
    from y3_test_job import TestJob
    from run_check import open_evidence
    output.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.gettempdir()).resolve()
    directory = scratch / ("MifaTrial-" + uuid4().hex)
    directory.mkdir()
    with ZipFile(package) as z:
        names = z.namelist()
        for name in names:
            if not (directory / name).resolve().is_relative_to(directory) or "\\" in name:
                raise ValueError(f"Unsafe path: {name}")
        manifest = json.loads(z.read("资源与文件清单.json"))
        assert len(set(names)) == len(names) and set(names) == {*manifest, "试玩说明.txt", "资源与文件清单.json"}
        for name, digest in manifest.items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
            assert Path(name).name != "archive_storage.json" and ".log" not in Path(name).parts, name
        z.extractall(directory)
        assert {p.split("/")[0] for p in manifest} == {project_name}
        assert len([p for p in manifest if p.endswith(".gmp")]) == 1
        assert all(".frost-room" not in p and "mp_002_scene" not in p for p in manifest)
        project = directory / project_name
        sdk = json.loads((project / "header.project").read_text(encoding="utf-8"))
        base = json.loads((WORKSPACE / project_name / "header.project").read_text(encoding="utf-8-sig"))
        assert sdk["project_id"] != base["project_id"]
        map_id=base["entry_map"]["id"]
        scene=project / "maps/EntryMap"
        gmp,=scene.glob("*.gmp")
        assert sdk["entry_map"]["id"] == json.loads((scene / "header.map").read_bytes())["id"] == map_id
        assert int(gmp.stem) == int.from_bytes(gmp.read_bytes()[:16], "big") == map_id
        # The editor may use a different Windows identity from the observer.
        # Pre-create only the empty log in this private, never-shipped extraction.
        log_dir = project / "maps/EntryMap/script/.log"
        log_dir.mkdir(exist_ok=True)
        (log_dir / "lua_player01_玩家_1.log").touch()
        job = TestJob(os.environ["COMSPEC"], ["/d", "/c", entry], cwd=project)
        with job:
            deadline = time.monotonic() + 120
            while True:
                logs = list((project / "maps/EntryMap/script/.log").rglob("lua_player01_*.log"))
                text = ""
                for log in logs:
                    with open_evidence(log) as handle:
                        data = handle.read()
                    if data:
                        text = data.decode("utf-8-sig", errors="replace")
                        break
                if all(key in text for key in ("[MIFA_ACCESS] entry=ordinary", "event=READY players=1",
                                               "phase=prepare", f"event=CAMP_MAP map={domain}", "action=load status=new balance=0")):
                    break
                if not job.active_process_count or time.monotonic() >= deadline:
                    if text:
                        (output / "普通房启动.log").write_bytes(data)
                    raise RuntimeError(f"Ordinary camp not observed: {len(logs)} logs")
                time.sleep(.25)
            (output / "普通房启动.log").write_bytes(data)
            job.graceful_close()
            deadline = time.monotonic() + 5
            while job.active_process_count and time.monotonic() < deadline:
                time.sleep(.1)
        result = {"包":package.name, "SHA256":hashlib.sha256(package.read_bytes()).hexdigest(),
                  "工程":project_name, "开发工程ID":str(base["project_id"]), "试玩工程ID":str(sdk["project_id"]), "地图ID":str(map_id),
                  "项目文件数":len(manifest), "包字节":package.stat().st_size, "干净档":True,
                  "入口":entry, "领域":domain, "模式":"ordinary", "人数":1, "阶段":"prepare",
                  "新账号余额":0, "已关闭本次进程":job.active_process_count == 0}
        print(json.dumps(result, ensure_ascii=False))
        (output / "试玩包复核.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    if directory.resolve().parent == scratch:
        shutil.rmtree(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--project", choices=["MifaExpeditionArena", "FrostCourtKK"], required=True)
    args = parser.parse_args()
    check(args.package, args.output, args.project)
