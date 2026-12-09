"""Measure the two P1 branches and the single surviving branch on the original screenshots."""
import argparse
import importlib.util
import json
import re
from pathlib import Path
from PIL import Image

geometry_module = Path(__file__).resolve().parents[1] / 'T16-03_引灯束锁敌与断束_20261130' / '复核光束画面.py'
spec = importlib.util.spec_from_file_location("beam_pixels", geometry_module)
pixels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pixels)


def measure(folder):
    log, = folder.glob("lua_player01*.log")
    rows = {}
    for line in log.read_text("utf-8-sig", errors="replace").splitlines():
        if "event=FORKBEAM_SCREEN " in line:
            r = dict(re.findall(r"(\w+)=([^\s]+)",line))
            rows[r["stage"],int(r["slot"])] = r
    images = {}
    for stage in ("idle","both","one","refilled"):
        with Image.open(folder/f"forkbeam_{folder.name}_p1_{stage}.png") as image:
            images[stage] = image.convert("RGB")
    report = []
    for slot in (1,2):
        both = rows["both",slot]
        endpoints = pixels.endpoints(both,*images["both"].size)
        idle_endpoints = pixels.endpoints(rows["idle",slot],*images["idle"].size)
        if any(abs(a-b)>.51 for p,q in zip(idle_endpoints,endpoints) for a,b in zip(p,q)):
            raise ValueError("Idle and both-branches screenshots have different geometry")
        bands=[pixels.coverage(images["both"],images["idle"],endpoints,n) for n in (0,-22,22)]
        # The first target has moved out. Measure its former visible line at its original projected position.
        one=pixels.coverage(images["one"],images["idle"],endpoints,0)
        report.append({"owner":1,"slot":slot,"world_target":int(both["target"]),
                       "both_source_and_target_pixels":endpoints,"both_vs_idle":bands,
                       "one_branch_scene_at_original_line":one,"visible_on_solo_stage":int(rows["one",slot]["shown"])})
    return {"run":folder.name,"seat":1,"size":list(images["both"].size),"slots":report,
            "method":"Sample 61 positions across the middle 60% of each projected branch. Search ±3 normal pixels for the established gold band and an RGB change of at least 55 vs the idle scene. Test parallel controls at ±22 pixels. After one branch is gone, measure the same two original line positions again."}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("room",type=Path)
    print(json.dumps(measure(parser.parse_args().room),ensure_ascii=False,indent=2))

