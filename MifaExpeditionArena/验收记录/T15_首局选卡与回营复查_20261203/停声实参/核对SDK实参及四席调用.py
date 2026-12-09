"""Execute the installed project's public Sound adapter against an argument recorder and count observed room calls."""
import argparse
from collections import Counter
import ctypes as ct
import hashlib
import json
from pathlib import Path
import re


HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]


def run_lua(lua,src):
    lib=ct.CDLL(str(lua))
    p=ct.c_void_p
    for name,result,args in (
        ("luaL_newstate",p,[]),("luaL_openlibs",None,[p]),("lua_close",None,[p]),
        ("luaL_loadbufferx",ct.c_int,[p,ct.c_char_p,ct.c_size_t,ct.c_char_p,ct.c_char_p]),
        ("lua_pcallk",ct.c_int,[p,ct.c_int,ct.c_int,ct.c_int,ct.c_ssize_t,p]),
        ("lua_tolstring",ct.c_char_p,[p,ct.c_int,p])):
        fn=getattr(lib,name);fn.restype=result;fn.argtypes=args
    state=lib.luaL_newstate()
    try:
        lib.luaL_openlibs(state)
        if lib.luaL_loadbufferx(state,src,len(src),b"local_adapter",None) or lib.lua_pcallk(state,0,1,0,0,None):
            raise ValueError(lib.lua_tolstring(state,-1,None))
        return lib.lua_tolstring(state,-1,None).decode()
    finally:lib.lua_close(state)


def actual_adapter(game):
    lua=game/"Package/ExternalResource/mock_mls/lua54.dll"
    script=PROJECT/"maps/EntryMap/script/y3"
    sound=script/"object/runtime_object/sound.lua"
    native=script/"meta/gameapi4.lua"
    src=b"""
local last
local owner={handle='owner'}
local entity={handle='same_sound'}
Class=function() return {} end
GameAPI={stop_sound=function(role,sound,immediate)
    assert(role==owner.handle and sound==entity.handle and type(immediate)=='boolean')
    last=immediate
end}
local adapter=(function()
"""+sound.read_bytes()+b"""
end)()
local rows={}
for _,test in ipairs{{'true',true},{'false',false},{'omitted'}} do
    last=nil
    adapter.stop(entity,owner,test[2])
    table.insert(rows,test[1]..'='..tostring(last))
end
return table.concat(rows,' ')
"""
    result=run_lua(lua,src)
    assert result=="true=false false=true omitted=true",result
    assert "function GameAPI.stop_sound(role, sound, immediately_stop) end" in native.read_text(encoding="utf-8")
    return dict(input_to_native=result,source=str(sound.relative_to(PROJECT)),native_meta=str(native.relative_to(PROJECT)),
                sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (sound,native,lua)})


def actual_room(room):
    owners=json.loads((room/"performance/seat_processes.json").read_bytes())
    span=json.loads((room/"P1暖局提交来源.json").read_bytes())["project_span_quality"]
    assert owners["run"]==room.name and span["verified_batch_sequence"]
    version=json.loads((room/"运行版本.json").read_bytes())
    base=json.loads((HERE.parent/"79f0af8cec194bdfa8c86f373baadc0c/运行版本.json").read_bytes())
    signatures=lambda d:{Path(r["path"]).name:r["sha256"].lower() for r in d["source_files"]}
    current=signatures(version)
    legacy=signatures(base)
    code_names=("mifa_feedback.lua","mifa_warm_sdk_spans.lua")
    if all(current[n]==legacy[n] for n in code_names):
        stop_path="legacy_sdk_true_forwards_false"
    else:
        for name in code_names:
            candidate=(HERE/("候选_"+name)).read_text(encoding="utf-8")
            tested=room/"受测声音源码"/name
            if (hashlib.sha256(tested.read_bytes()).hexdigest()!=current[name] or
                    tested.read_text(encoding="utf-8")!=candidate):
                raise ValueError(f"Unrecognized game stop instrumentation: {name}")
        stop_path="project_stop_native_forwards_true"
    result={}
    for seat,d in sorted(owners["seats"].items()):
        sounds=Counter(); stops=Counter();choices=Counter();options=Counter();errors=Counter()
        opened={};retired={};confirmed={};cleared=[]
        with (room/d["log"]).open("rb") as stream:
            for index,line in enumerate(stream):
                if b"event=FEEDBACK_" not in line:continue
                tag=re.search(rb" event=(FEEDBACK_[A-Z_]+) ",line)
                if not tag:continue
                tag=tag[1].decode()
                if tag not in ("FEEDBACK_AUDIO","FEEDBACK_STOP","FEEDBACK_STOP_ERROR","FEEDBACK_CLEAR"):continue
                r={k.decode():v.decode() for k,v in re.findall(rb"(\w+)=([^\s]+)",line.split(b"[MIFA] ",1)[1])}
                assert r["client"]==r["viewer"]==seat and r["run"]==room.name
                if tag=="FEEDBACK_AUDIO" and r["native"]=="1":
                    sounds[r["kind"]]+=1
                    if r["kind"]=="choice_open":
                        options[(r["sound"],r["path"])]+=1
                        assert r["token"] not in opened
                        opened[r["token"]]=[index,int(r["frame"])]
                    if r["kind"]=="choice_confirm":
                        assert r["token"] not in confirmed
                        confirmed[r["token"]]=[index,int(r["frame"])]
                if tag=="FEEDBACK_STOP":
                    stops[r["reason"]]+=1
                    if r["kind"]=="choice_open":
                        choices[r["reason"]]+=1
                        assert r["token"] not in retired
                        retired[r["token"]]=[index,int(r["frame"]),r["reason"]]
                if tag=="FEEDBACK_STOP_ERROR":errors[r["reason"]]+=1
                if tag=="FEEDBACK_CLEAR":cleared.append([int(r["round"]),r["reason"],int(r["voices"]),int(r["loops"])])
        matched=0
        for token,(index,frame,reason) in retired.items():
            assert token in opened and opened[token][0]<index
            if token in confirmed and reason=="priority":
                end,confirm_frame=confirmed[token]
                if index<end and frame==confirm_frame:matched+=1
        result[seat]=dict(pid=d["pid"],native_voice_starts=dict(sounds),explicit_retirement_marks=dict(stops),
                          explicit_choice_open_retirement_marks=dict(choices),logged_stop_errors=dict(errors),
                          choice_open_retired_and_same_token_confirmed_at_same_frame=matched,
                          native_choice_confirm_count=len(confirmed),game_audio_clear_records=cleared,
                          native_choice_variants={f"{k}/{path}":n for (k,path),n in options.items()})
    return dict(run=room.name,seats=result,measured_stop_path=stop_path,verified_files={n:current[n] for n in code_names},
                P1_warm_verified_sdk_spans={k:span["kinds"][k] for k in ("audio_play","audio_stop")})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("--game",type=Path,default=Path("D:/Program Files/y3/games/2.0/game"))
    args=parser.parse_args()
    evidence=dict(adapter=actual_adapter(args.game),room=actual_room(args.room))
    out=args.room/"原生停声实参回放与实战调用.json"
    out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print(evidence["adapter"]["input_to_native"],evidence["room"]["P1_warm_verified_sdk_spans"])
    for seat,row in evidence["room"]["seats"].items():print(seat,row["native_choice_variants"],row["explicit_choice_open_retirement_marks"],row["logged_stop_errors"])
