"""Replay recorded four-client inputs against old and candidate Lua with the installed Y3 Lua 5.4 DLL."""
import argparse
from collections import Counter, defaultdict
import ctypes as ct
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / "header.project").is_file())
SOURCE = PROJECT / "maps/EntryMap/script"
FIELDS = re.compile(rb"\b(\w+)=([^\s]+)")
WANTED = {b"XP_TEAM", b"CHOICE_APPLIED", b"ATTUNE_QUEUED", b"BOSS_SPAWN", b"BOSS_VIEW", b"DAMAGE_APPLIED"}
TOKENS = [b" event=" + event + b" " for event in WANTED]

def digest(blob):
    return hashlib.sha256(blob).hexdigest()

def records(path, room):
    events, attunes, boss_ids, boss_state = [], {}, {}, {}
    counts = Counter()
    for line in path.read_bytes().splitlines():
        if not any(token in line for token in TOKENS):
            continue
        fields = {k.decode(): v.decode() for k,v in FIELDS.findall(line)}
        assert fields["run"] == room
        n, event = int(fields["round"]), fields["event"]
        if event == "XP_TEAM":
            row = (n,"xp",fields["level"],fields["xp"],fields["threshold"])
        elif event == "ATTUNE_QUEUED":
            attunes[fields["reward"]] = (fields["spell"],fields["node"])
            continue
        elif event == "CHOICE_APPLIED":
            option = fields["option"]
            row = (n,"choice",fields["player"],option)
            if option.startswith("EL_"):
                row += attunes.pop(fields["reward"])
        elif event == "BOSS_SPAWN":
            boss_ids[n] = fields["target"]
            continue
        elif event == "BOSS_VIEW":
            row = (n,"boss",fields["phase"],fields["hp"],fields["max_hp"],
                   fields["transition"],fields["defeated"],fields["returning"])
            boss_state[n] = row
        elif n in boss_state and fields["target"] == boss_ids.get(n):
            st = boss_state[n]
            row = (*st[:3],fields["actual"],*st[4:])
            boss_state[n] = row
        else:
            continue
        events.append(" ".join(map(str,row)))
        counts[event] += 1
    assert set(boss_ids) == {1,2,3,4} and not attunes
    return events, counts

def lua(dll, code):
    lib = ct.CDLL(str(dll.resolve()))
    p,s = ct.c_void_p,ct.c_char_p
    for nm,r,a in [
        ("luaL_newstate",p,[]),("luaL_openlibs",None,[p]),
        ("luaL_loadbufferx",ct.c_int,[p,s,ct.c_size_t,s,s]),
        ("lua_pcallk",ct.c_int,[p,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,p]),
        ("lua_tolstring",s,[p,ct.c_int,p]),("lua_close",None,[p]),
    ]:
        fn=getattr(lib,nm);fn.restype=r;fn.argtypes=a
    state = lib.luaL_newstate()
    if not state:raise MemoryError("Could not initialize Lua")
    try:
        lib.luaL_openlibs(state)
        status=lib.luaL_loadbufferx(state,code,len(code),b"@HUD replay",None)
        if not status:status=lib.lua_pcallk(state,0,1,0,0,None)
        value=lib.lua_tolstring(state,-1,None).decode()
        if status:raise RuntimeError(value)
        return value
    finally:
        lib.lua_close(state)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    ap.add_argument("lua_dll",type=Path)
    args = ap.parse_args()
    modules={"oldxp":HERE/"经验HUD修前.lua","oldboss":HERE/"首领HUD修前.lua",
             "newxp":HERE/"经验HUD修后.lua","newboss":HERE/"首领HUD修后.lua",
             "mifa_spell_build":SOURCE/"mifa_spell_build.lua"}
    logs=sorted(args.room.glob("lua_player*.log"))
    assert len(logs)==4
    stream,counts=records(logs[0],args.room.name)
    for log in logs[1:]:
        more,c=records(log,args.room.name)
        assert more==stream and c==counts,log
    preamble = ["arg={}; local modules={}; function require(name) if not modules[name] then modules[name]=assert(package.preload[name],name)() end;return modules[name] end"]
    for name,path in modules.items():
        body=path.read_text(encoding="utf-8-sig")
        assert "]=====]" not in body
        preamble.append(f"package.preload['{name}']=assert(load([=====[{body}]=====], '@{name}'))")
    code="\n".join(preamble)+"\ninput=[=====[\n"+"\n".join(stream)+"\n]=====]\n"
    body=(HERE/"HUD差分回放.lua").read_text(encoding="utf8")
    code+="local run=assert(load([=====["+body+"]=====], '@HUD replay'))\nlocal ok,value=xpcall(run,debug.traceback);assert(ok,value);return value"
    result=lua(args.lua_dll,code.encode())
    rounds=[]
    totals=defaultdict(lambda:defaultdict(lambda:[0,0]))
    for line in result.splitlines():
        kind,seat,round_,method,a,b=line.split("\t")
        totals[kind][method][0]+=int(a);totals[kind][method][1]+=int(b)
        rounds.append(dict(view=kind,seat=int(seat),round=int(round_),method=method,before=int(a),after=int(b)))
    output=dict(room=args.room.name,counts=counts,totals=totals,rounds=rounds,
                inputs={path.name:digest(path.read_bytes()) for path in [*logs,*modules.values(),args.lua_dll]})
    (HERE/"C四局原始回放.json").write_text(json.dumps(output,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(counts);print(json.dumps(totals))
if __name__=="__main__":
    main()
