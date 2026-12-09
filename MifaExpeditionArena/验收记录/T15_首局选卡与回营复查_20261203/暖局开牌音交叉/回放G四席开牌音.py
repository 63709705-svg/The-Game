"""Replay all four G clients' real opening tokens and click intervals against the diagnostic Lua."""
import ctypes as ct
import json
from pathlib import Path
import re


HERE=Path(__file__).resolve().parent
ROOM=HERE.parent/"d0899f7c2233412db82149b098de70d2"


def run():
    manifest=json.loads((ROOM/"performance/seat_processes.json").read_text())
    data=[]
    for s,owner in sorted(manifest["seats"].items()):
        tokens={}
        with (ROOM/owner["log"]).open("rb") as f:
            for row in f:
                if b" event=NATURAL_CARD_TRACE " not in row:continue
                fields={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",row)}
                if fields.get("action") in ("rebuild_begin","request_begin") and fields.get("token"):
                    tokens.setdefault(fields["token"],{}).setdefault(fields["action"],int(fields["counter_ns"]))
        for token,marks in tokens.items():
            if "rebuild_begin" not in marks or "request_begin" not in marks:continue
            match=re.fullmatch(r"(\d+)/r\1\.level(\d+)/r\1\.p"+s+r"\.q\d+",token)
            warm=bool(s=="1" and match and int(match[1])>=2 and int(match[2])>=16)
            delayed=warm and (int(match[1])+int(match[2]))%2==0
            data.append([int(s),token,(marks["request_begin"]-marks["rebuild_begin"])//1000,warm,delayed])
    dll=Path(r"D:\Program Files\y3\games\2.0\game\Package\ExternalResource\mock_mls\lua54.dll")
    core=ct.CDLL(str(dll));p=ct.c_void_p;string=ct.c_char_p
    signatures={"luaL_newstate":(p,[]),"luaL_openlibs":(None,[p]),"lua_close":(None,[p]),
        "luaL_loadbufferx":(ct.c_int,[p,string,ct.c_size_t,string,string]),"lua_pcallk":(ct.c_int,[p,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,p]),
        "lua_tolstring":(string,[p,ct.c_int,p])}
    for name,(t,args) in signatures.items():
        fn=getattr(core,name);fn.argtypes=args;fn.restype=t
    lua=(HERE/"mifa_choice_audio_study.lua").read_text(encoding="utf-8-sig")
    rows=",".join("{%d,%s,%d,%s,%s}"%(s,json.dumps(t),us,str(w).lower(),str(d).lower()) for s,t,us,w,d in data)
    prog="local factory=(function()\n"+lua+"\nend)()\nlocal examples={"+rows+"}\n"+r"""
local t=0
python={debug_ns_timestamp=function() return t end}
local played,stops,markers=0,0,{}
local function native(p,key,point,volume,loop)
    assert(p and key==134299899 and point==nil and volume==48 and loop==false)
    played=played+1
    return {stop=function() stops=stops+1 end},'2d','unused','ok'
end
local function mark(kind,payload)
    assert(kind=='NATURAL_CHOICE_AUDIO')
    markers[#markers+1]=payload
end
local api=factory.new(mark,native,true)
for _,e in ipairs(examples) do
    local s,token,click_us,eligible,delay=table.unpack(e)
    t=t+2000000000; local start=t
    local p={get_id=function() return s end}
    local previous=played;markers={}
    local h,path=api.play(p,134299899,48,token)
    assert(played==previous+(delay and 0 or 1))
    if delay then
        assert(path=='study_deferred' and click_us>250000)
        t=start+249999999;api.step(p);assert(played==previous)
        t=start+250000000;api.step(p)
    end
    t=start+click_us*1000;api.step(p);api.step(p)
    assert(played==previous+1 and #markers==(eligible and 3 or 0))
    if eligible then
        assert(markers[1]:match('stage=eligible') and markers[1]:match(delay and 'arm=delayed' or 'arm=normal'))
        assert(markers[2]:match('stage=native_begin') and markers[3]:match('stage=native_end') and markers[3]:match('native=1 path=2d'))
    end
    local n=stops;h:stop(p,true);assert(stops==n+1)
end
"""
    encoded=prog.encode("utf-8");st=core.luaL_newstate()
    try:
        core.luaL_openlibs(st)
        rc=core.luaL_loadbufferx(st,encoded,len(encoded),b"@warm-audio-G-replay",None)
        if not rc:rc=core.lua_pcallk(st,0,0,0,0,None)
        if rc:raise RuntimeError(core.lua_tolstring(st,-1,None))
    finally:core.lua_close(st)
    elig=[row for row in data if row[3]]
    return dict(room=ROOM.name,replayed_shown_and_clicked_tokens=len(data),eligible_P1=len(elig),
        immediate=sum(not r[4] for r in elig),delayed=sum(r[4] for r in elig),
        all_four_seats={str(s):sum(r[0]==s for r in data) for s in range(1,5)},
        least_real_ready_to_click_ms_among_delayed=min(r[2] for r in elig if r[4])/1000,
        scope="Actual archived offer/click intervals fed to the real Lua diagnostic with mock native audio and deterministic monotonic time.")


if __name__=="__main__":
    d=run();print(d)
    (HERE/"G四席开牌音离线复测.json").write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
