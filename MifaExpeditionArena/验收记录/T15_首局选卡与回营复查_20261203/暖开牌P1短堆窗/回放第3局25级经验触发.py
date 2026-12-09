"""Replay the real P1 XP-to-menu schedule without starting any ETW session or client."""
import csv
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from warm_menu_trigger import MenuTrigger


def measure(room):
    t=MenuTrigger(room.name)
    cases=[]
    for line in (room/'lua_player01_test_account1.log').open('rb'):
        t.observe(line)
    assert t.due_s and t.rebuild_ns and t.click_ns
    with (room/'performance/party-soak-vm/vm.csv').open(encoding='utf-8-sig',newline='') as s:
        for r in csv.DictReader(s):
            if r['seat']=='1' and r['op']=='98' and int(r['flags'])&4096 and int(r['size_B']) in (532480,536576) and t.rebuild_ns<=int(r['qpc_ticks'])*100<=t.click_ns:
                cases.append(dict(qpc=int(r['qpc_ticks']),tid=int(r['tid']),size_B=int(r['size_B'])))
    return dict(room=room.name,from_level=t.from_level,to_level=t.level,trigger_QPC_ns=t.marker_ns,
        trigger_tick=t.marker_tick,planned_start_qpc_s=t.due_s,open_qpc_ns=t.rebuild_ns,
        click_qpc_ns=t.click_ns,planned_lead_s=t.rebuild_ns/1e9-t.due_s,
        menu_within_scheduled_14_5s=t.due_s<=t.rebuild_ns/1e9<t.click_ns/1e9<=t.due_s+14.5,requests=cases)


if __name__=='__main__':
    args=list(map(Path,sys.argv[1:]))
    out=[measure(p) for p in args[:-1]]
    args[-1].write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print([(r['room'],round(r['planned_lead_s'],3),r['menu_within_scheduled_14_5s'],len(r['requests'])) for r in out])

