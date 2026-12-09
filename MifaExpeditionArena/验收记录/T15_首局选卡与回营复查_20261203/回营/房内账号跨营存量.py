"""Measure retained keys and serialized values of the exact per-room account fixture after each camp."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import re
HERE=Path(__file__).resolve().parent
replay=runpy.run_path(str(HERE/"用真实四局回放HUD.py"))
SOURCE=replay["SOURCE"]
def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument("room",type=Path);cli.add_argument("lua_dll",type=Path)
    a=cli.parse_args()
    reserve=json.loads((a.room/"performance/party_soak.json").read_text(encoding="utf-8-sig"))
    log=next(a.room.glob("lua_player01*.log"))
    ops=[]
    for line in log.open("rb"):
        if b" event=TRAINING_PAYLOAD " not in line:continue
        d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
        assert d["run"]==a.room.name
        row=reserve["seats"][d["player"]]["rounds"][int(d["round"])-1]
        assert row["reward"]==int(d["reward"]) and row["match"]==d["match"]
        seal=d["reward"] in (("160",) if d["outcome"]=="win" else ("100",))
        ops.append(" ".join([d[k] for k in "round player match outcome reason ticks kills personal_kills level xp total_xp".split()]+[str(int(seal)),str(row["balance"])]))
    assert len(ops)==4*reserve["cycles"]
    parts=["local modules={};function require(k) if not modules[k] then modules[k]=assert(package.preload[k],k)() end;return modules[k] end"]
    inputs={}
    for name,file in [("account","mifa_account.lua"),("fixture","mifa_natural_party_check.lua"),("y3.tools.json","y3/tools/json.lua")]:
        src=SOURCE/file;blob=src.read_bytes();inputs[file]=hashlib.sha256(blob).hexdigest()
        parts.append(f"package.preload['{name}']=assert(load([=====[{blob.decode('utf-8-sig')}]=====], '@{name}'))")
    parts+=["local room='"+a.room.name+"'", "local stream=[=====[\n"+"\n".join(ops)+"\n]=====]"]
    parts+=[r"""
local account,backend=require('account'),require('fixture').room_accounts()
local table_name,seats=debug.getupvalue(backend.read,1)
assert(table_name=='seats' and #seats==4)
local players={}
for i=1,4 do players[i]={get_id=function() return i end} end
local result={}
for line in stream:gmatch('[^\n]+') do
    local d={};for v in line:gmatch('%S+') do d[#d+1]=v end
    local n,id=tonumber(d[1]),tonumber(d[2])
    local db=account.open(players[id],backend,'T'..room)
    local ok,code=db.settle{player_id=id,match_id=d[3],outcome=d[4],reason=d[5],ticks=tonumber(d[6]),kills=tonumber(d[7]),
         personal_kills=tonumber(d[8]),level=tonumber(d[9]),xp=tonumber(d[10]),total_xp=tonumber(d[11]),seal_success=d[12]=='1'}
    assert(ok and code=='submitted',tostring(code))
    local loaded,_,state=account.open(players[id],backend,'T'..room).load()
    assert(loaded and state.balance==tonumber(d[13]))
    if id==4 then
        local keys,chars=0,0
        for _,store in ipairs(seats) do for key,val in pairs(store) do keys=keys+1;chars=chars+#key+#val end end
        result[#result+1]=('%d,%d,%d'):format(n,keys,chars)
    end
end
return table.concat(result,'\n')
"""]
    result=replay["lua"](a.lua_dll,"\n".join(parts).encode()).splitlines()
    rows=[dict(zip(["cycle","keys","key_and_value_utf8_B"],map(int,row.split(",")))) for row in result]
    out={"room":a.room.name,"payload_log_sha256":hashlib.sha256(log.read_bytes()).hexdigest(),"modules":inputs,"camps":rows}
    (HERE/("房内账号留存_"+a.room.name+".json")).write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(rows)
if __name__=="__main__":main()
