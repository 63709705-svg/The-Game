-- Same public operation key is deliberately submitted by two different player handles.
local Meta=require 'mifa_account'
local json=require 'y3.tools.json'
local unique='T'..('e'):rep(32)
local localdb,persist={},{}
local fail=0
local function copy(v)return json.decode(json.encode(v))end
local function id(p,k)return tostring(p:get_id())..':'..k end
local backend={
    read=function(p,k)return localdb[id(p,k)]end,
    write=function(p,k,v)if fail==p:get_id() then error('isolated write failure') end;localdb[id(p,k)]=v end,
    upload=function()persist=copy(localdb)end,training=function()return nil end
}
local function player(i)return {get_id=function()return i end}end
local function view(a,balance,rank)
    local ok,_,s=a.load();assert(ok and s.balance==balance and s.rank==rank);return s
end
local seats={}
for i=1,2 do
    seats[i]=Meta.open(player(i),backend,unique)
    view(seats[i],0,0)
    local ok,why=seats[i].buy('same-both',0,'prepare','RS_001')
    assert(not ok and why=='insufficient')
    local receipt={match_id='s.r1',player_id=i,outcome='win',reason='boss_defeated',ticks=40,kills=1,personal_kills=1,level=1,xp=0,total_xp=0,seal_success=false}
    assert(seats[i].settle(receipt));view(seats[i],100,0)
end
assert(seats[1].buy('same-both',0,'prepare','RS_001'));view(seats[1],0,1);view(seats[2],100,0)
fail=2
local ok,why=seats[2].buy('same-both',0,'prepare','RS_001');assert(not ok and why=='write_failed')
view(seats[2],100,0);view(seats[1],0,1)
fail=0
assert(seats[2].buy('same-both',0,'prepare','RS_001'));view(seats[2],0,1)
for i=1,2 do
    localdb=copy(persist)
    local a=Meta.open(player(i),backend,unique)
    assert(view(a,0,1).permanent_percent==7)
    local ok,code=a.buy('same-both',0,'prepare','RS_001');assert(ok and code=='already_present')
    assert(view(a,0,1).revision==2)
end
print('PASS two new accounts: insufficient at 0, each earns exactly 100, P1 purchase changes only P1; P2 write failure keeps 100/0, retry and replay each durable head = 0/1 revision 2.')
dofile('playtest_assets/test_account.lua')
