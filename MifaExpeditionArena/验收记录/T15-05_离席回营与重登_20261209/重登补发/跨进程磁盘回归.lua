-- The harness starts a fresh process per call, each with the production Lua code.
-- These disposable files substitute for Y3 private archive upload.
local Session=require 'mifa_account_session'
local json=require 'y3.tools.json'
local mode,run,seal=stage_name,receipt_match,seal_bonus
local accounts=mode=='solo' and {202} or mode=='writer' and {101,202} or {202,101}
local players,active,cache,signals,handlers={},{},{},{},{}
local source
local logs={}
local function path(aid) return archive_directory..'/'..aid..'.json' end
local function read_owner(aid)
    local f=io.open(path(aid),'rb')
    if not f then return {} end
    local t=json.decode(f:read('a'));f:close();return t
end
for i,aid in ipairs(accounts) do
    players[i]={aid=aid,get_id=function()return i end,get_platform_id=function()return aid end}
    active[i]=true
    cache[aid]=read_owner(aid)
end
local backend={
    read=function(p,key)return cache[p.aid][key] end,
    write=function(p,key,v)
        assert(active[p:get_id()],'attempt to change an absent account')
        cache[p.aid][key]=v
    end,
    upload=function(p)
        assert(active[p:get_id()],'attempt to upload an absent account')
        local f=assert(io.open(path(p.aid),'wb'));assert(f:write(json.encode(cache[p.aid])));f:close()
    end,
}
y3={sync={onSync=function(k,fn)handlers[k]=fn end,send=function(k,data)signals[#signals+1]={k,data,source} end},
    player={with_local=function(fn)
        for i,p in ipairs(players) do if active[i] then source=p;fn(p) end end
    end}}
local session=Session.new{settlement_handoff=true,backend=backend,profile_key='T'..('c'):rep(32),
    player=function(i)return players[i] end,online=function(i)return active[i] end,
    roster=function() local a={};for i in ipairs(players) do a[#a+1]=i end;return a end,
    record=function(kind,text)
        if kind=='ACCOUNT_HANDOFF' then logs[#logs+1]=text end
    end}
session.prepare();session.step();session.step();assert(session.ready())
if mode=='writer' then
    assert(session.reserve_match(run))
    active[2]=false
    local locked={}
    for i=1,2 do
        locked[i]={match_id=run,player_id=i,outcome='loss',reason='all_down',ticks=450,
            kills=10,personal_kills=i,level=2,xp=4,total_xp=15,seal_success=seal}
    end
    local ok,_,witness=session.seal_match(run,locked)
    assert(ok and witness[1] and not witness[2])
    assert(session.settle(1,locked[1]) and session.ack_match(run,1))
elseif mode~='stop_before_ack' then
    for _,s in ipairs(signals) do handlers[s[1]](s[2],s[3]) end
end
local result={}
for i,p in ipairs(players) do
    local v=session.snapshot(i)
    result[tostring(p.aid)]={balance=v.profile.balance,revision=v.profile.revision,
        status=v.handoff_status or 'ready'}
end
return json.encode({accounts=result,log=logs,ack_messages=#signals})
