"""Compare actual bound popup labels under supplied camera projections, with original Y3 Lua and four rounds of pickup inputs."""
from pathlib import Path
import argparse
import ctypes as ct
from hashlib import sha256
import json
import re
import runpy
HERE=Path(__file__).resolve().parent
other=runpy.run_path(str(HERE.parent/"回营/用真实四局回放HUD.py"))
def inputs(room):
    events=[]
    pending={}
    files=list(room.glob("lua_player01*.log"))
    assert len(files)==1
    for raw in files[0].open("rb"):
        if b" event=XP_PICKUP " not in raw and b" event=XP_TEAM " not in raw:continue
        d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",raw)}
        assert d["run"]==room.name
        key=d["id"]
        if d["event"]=="XP_PICKUP":
            assert key not in pending
            pending[key]=d
        else:
            s=pending.pop(key)
            assert all(d[k]==s[k] for k in ["round","tick","id","player"]) and s["amount"]==d["gained"]
            events.append(" ".join(s[k] for k in ("round","tick","id","player","amount","x","y"))+" "+" ".join(d[k] for k in ("level","xp","threshold")))
    assert not pending and events
    return events,files[0]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path);ap.add_argument("lua_dll",type=Path)
    ap.add_argument("--candidate",type=Path,default=HERE/"mifa_growth_view.lua")
    ap.add_argument("--out",type=Path,default=HERE)
    args=ap.parse_args()
    # This offline replay can run alongside a real room. Use idle CPU priority in our own process.
    if hasattr(ct,"windll"):
        kernel=ct.windll.kernel32
        kernel.GetCurrentProcess.restype=ct.c_void_p
        kernel.SetPriorityClass.argtypes=[ct.c_void_p,ct.c_ulong]
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x40):raise OSError("idle priority")
    src={"mifa_spell_build":other["SOURCE"]/"mifa_spell_build.lua", "baseline":HERE.parent/"回营/经验HUD修后.lua","candidate":args.candidate}
    parts=["arg={lua_mifa_natural_party='yes'};local mods={};function require(k) if not mods[k] then mods[k]=assert(package.preload[k],k)() end;return mods[k] end"]
    for name,file in src.items():
        parts.append(f"package.preload['{name}']=assert(load([=====[{file.read_text(encoding='utf-8-sig')}]=====], '@{name}'))")
    events,log=inputs(args.room)
    parts+=["input=[=====[\n"+"\n".join(events)+"\n]=====]",
            "local run=assert(load([=====["+(HERE/"飘字差分.lua").read_text(encoding="utf8")+"]=====], '@popup replay'));local ok,v=xpcall(run,debug.traceback);assert(ok,v);return v"]
    result=other["lua"](args.lua_dll,"\n".join(parts).encode()).splitlines()
    totals=[]
    for line in result:
        mode,*values=line.split()
        totals.append(dict(camera=mode,**dict(zip(("cycle","acquired","created","reused","peak_idle","peak_bound","removed","rebind_same","rebind_changed","writes_before","writes_after"),map(int,values),strict=True))))
    dest=args.out/("飘字实录输入回放_"+args.room.name+".json")
    dest.write_text(json.dumps(dict(room=args.room.name,input_count=len(events),cases=totals,
                   sources={str(p.name):sha256(p.read_bytes()).hexdigest() for p in [*src.values(),args.lua_dll,log]},
                   cameras="Scripted projections. Native visibility and allocation counts require in-room PICKUP_LABEL_CACHE."),indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(dest.name,len(events),totals)
if __name__=="__main__":main()
