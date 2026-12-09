"""从工作区原始客户端日志复算，使用指定 Y3 Lua 库执行当前工程战斗和选卡用例。"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import re

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / "header.project").is_file())
ARCHIVE = PROJECT / "验收记录"
ASSETS = PROJECT / "playtest_assets"
RUNNER = ARCHIVE / "T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
SINGLE_ROOMS = {
    "hexbomb": "33ce99ada0524e89af520e974d5c6e98", "phantom": "c1ed3710783e4c4d8fcf5caeaaa7c2a9",
    "familiar": "2dff3585220b4b5688454abcb8fee3b3", "rockyroad": "96125ffcd7c7408ba1ee5bce0865a83e",
    "vine": "867e4ee27f7f46e3b2901324b8a550f7", "buzzsaw": "6dc4e68717fa4613808f5f507d659dbe",
    "lampfield": "0a1c0fa961ca452bbb63c955e489b721",
    "spell_attributes": "0aa11e0baf1e4250a9b0b00dae1fafe6", "orb_feedback": "c1060c6c942d44a5b6ddca717a5eb8e5",
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run_lua(dll, suite, script=None):
    args = [sys.executable, "-B", "-X", "utf8", str(RUNNER), str(PROJECT), suite, str(dll)]
    if script: args += ["--external", str(script)]
    result = subprocess.run(args, cwd=PROJECT, capture_output=True, encoding="utf8", errors="replace")
    if result.returncode:
        raise ValueError(result.stdout + result.stderr)
    return result.stdout.splitlines()

def road_segment_receipts(folder):
    from verify_rockyroad import read_native_rows, xy, distance, ROLES
    trace=None
    for path in sorted(folder.glob("lua_player*.log")):
        rows=read_native_rows(path,folder.name)
        def select(event,**match):
            return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in match.items())]
        result={}
        for phase,cast in zip(("base","turn"),select("ROAD_START",spell="SP_015")):
            positions={r["role"]:xy(r) for r in select("ROCKYROADCHECK_TARGET",phase=phase)}
            targets={r["role"]:r["target"] for r in select("ROCKYROADCHECK_TARGET",phase=phase)}
            place,=select("ROCKYROADCHECK_PLACE",phase=phase,age=27)
            nodes=select("ROAD_NODE",id=cast["id"])
            samples=[]
            for age in range(6,54,6):
                if age==30:
                    positions.update(second=xy(place,"sx","sy"),gap=xy(place,"gx","gy"))
                by_target={}
                for role in ROLES:
                    covering=[i for i,row in enumerate(nodes,1) if int(row["age"])<=age and
                              distance(positions[role],xy(row,"ax","ay"),xy(row,"bx","by"))<=55]
                    key=f'{cast["key"]}.a{age}.t{targets[role]}'
                    hp=select("DAMAGE_APPLIED",spell="SP_015",key=key,target=targets[role])
                    assert len(hp)==int(bool(covering))
                    by_target[role]={"covering_segment_ids":covering,"damage_receipts":len(hp)}
                samples.append({"age":age,"targets":by_target})
            result[phase]=samples
        assert trace is None or trace==result
        trace=result
    return trace

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dll", type=Path)
    dll=parser.parse_args().dll.resolve()
    sys.path.insert(0,str(ASSETS))
    code=PROJECT/"maps/EntryMap/script"
    build=code/"mifa_build_config_data.lua"
    modules=("mifa_combat","mifa_area_spells","mifa_spell_build","mifa_build_config_data",
             "mifa_build_config_loader","mifa_build_card_rules","mifa_progression","mifa_hexbomb",
             "mifa_phantom","mifa_familiar","mifa_rockyroad","mifa_vine","mifa_buzzsaw")
    report={"lua_sha256":sha(dll),
            "runtime_sha256":{m:sha(code/(m+".lua")) for m in modules},
            "sheet_rows":{str(r):sid for r,sid in (
                (8,"SP_003"),(12,"SP_007"),(14,"SP_009"),(15,"SP_010"),(18,"SP_013"),
                (19,"SP_014"),(20,"SP_015"),(23,"SP_018"),(27,"SP_022"),(30,"SP_025"),
                (106,"AU_076"),(107,"AU_077"))},"native":{},"current":{}}
    definitions=build.read_text(encoding="utf8").splitlines()
    report["deployed_base_parameters"]={
        sid:next(s.strip() for s in definitions if re.search("id='"+sid+"',name=",s))
        for sid in report["sheet_rows"].values() if sid.startswith("SP_")}
    for name, room_code in SINGLE_ROOMS.items():
        folder,=ARCHIVE.glob("*/**/"+room_code)
        verify=importlib.import_module("verify_"+name).verify
        if name=="spell_attributes":
            result=verify(folder)
        elif name=="orb_feedback":
            result=verify(folder,folder)
        else:
            result=verify(folder,2)
        if name=="rockyroad":
            result["per_target_per_segment"]=road_segment_receipts(folder)
        report["native"][name]={"room":folder.relative_to(PROJECT).as_posix(),
            "log_sha256":{p.name:sha(p) for p in sorted(folder.glob("lua_player*.log"))},"result":result}
        print("native",name,room_code,flush=True)
    area_dir=ARCHIVE/"三术与刻印_20261125"
    logs=sorted(area_dir.glob("三术四端P*.log"))
    report["native"]["areas"]={"room":area_dir.relative_to(PROJECT).as_posix(),
        "log_sha256":{p.name:sha(p) for p in logs},"result":importlib.import_module("verify_area_spells").verify(logs)}
    suites=["test_"+name+"_edges_offline" for name in ("hexbomb","phantom","familiar","rockyroad","vine","buzzsaw")]
    suites+=["test_lampfield_offline","test_spell_attributes_offline","test_orb_miss_feedback_offline",
             "test_stationary_blades_offline","test_wings_imprint_offline","test_cardinal_imprint_offline",
             "test_falling_multi_offline","test_falling_hunt_offline","test_familiar_imprint_offline",
             "test_lamp_guard_offline","test_signature_solar_offline"]
    for suite in suites:
        report["current"][suite]={"sha256":sha(ASSETS/(suite+".lua")),"lines":run_lua(dll,suite)}
        print("Lua",suite,flush=True)
    for local in ("常规领卡与两种刻印","基础术式临界拍"):
        path=HERE/(local+".lua")
        report["current"][local]={"sha256":sha(path),"lines":run_lua(dll,"design",path)}
    (HERE/"原房回执与当前规则.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

if __name__=="__main__":
    main()
