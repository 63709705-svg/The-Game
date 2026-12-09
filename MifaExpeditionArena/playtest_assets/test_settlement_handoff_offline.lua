-- Start with independent account archives, then cold-open them with new seat handles.
local Session=require 'mifa_account_session'
local Account=require 'mifa_account'
local json=require 'y3.tools.json'
local ns='T'..('a'):rep(32)
local journal=Account.key(ns)..'J'
local disk={}
local function copy(v) return json.decode(json.encode(v)) end
local function room(aids,keys)
    local seats,cache,online,events={},{},{},{}
    local controls={}
    for index,aid in ipairs(aids) do
        local owner=keys and keys[index] or tostring(aid)
        seats[index]={owner=owner,get_id=function()return index end,get_platform_id=function()return aid end}
        cache[owner]=copy(disk[owner] or {})
        online[index]=true
    end
    local backend={}
    function backend.read(p,k) return cache[p.owner][k] end
    function backend.write(p,k,raw)
        if controls.block_journal==p.owner and k==journal then error('journal unavailable') end
        if controls.block_head==p.owner and k==Account.key(ns) then error('offline account write') end
        if controls.block_ack==p.owner and k==journal and controls.credited then error('interrupted cleanup') end
        cache[p.owner][k]=raw
    end
    function backend.upload(p)
        if controls.fail_upload then controls.fail_upload=false;error('dropped upload') end
        disk[p.owner]=copy(cache[p.owner])
    end
    local handlers,signals={},{}
    local source
    y3={player={with_local=function(fn)
        for _,p in ipairs(seats) do if online[p:get_id()] then source=p;fn(p) end end
    end},sync={onSync=function(name,fn)handlers[name]=fn end,send=function(name,data)
        signals[#signals+1]={name,data,source}
    end}}
    local ctx={settlement_handoff=true,profile_key=ns,backend=backend,
        player=function(id)return seats[id] end,online=function(id)return online[id]==true end,
        roster=function() local r={};for id in ipairs(seats) do r[#r+1]=id end;return r end,
        record=function(e,s)
            events[#events+1]=e..' '..s
            if e=='ACCOUNT_HANDOFF' and s:find('action=recover ',1,true) and s:find('code=submitted',1,true) then
                controls.credited=true
            end
        end}
    local session=Session.new(ctx)
    local function load()
        session.prepare()
        session.step();session.step()
        for _,s in ipairs(signals) do handlers[s[1]](s[2],s[3]) end
        return session.ready()
    end
    local function snapshot(id)
        local ok,code,p=Account.open(seats[id],backend,ns).load()
        assert(ok,code);return p
    end
    return {s=session,load=load,online=online,events=events,controls=controls,profile=snapshot}
end
local function match(i)
    return ('%032x'):format(i)..'.r1'
end
local function payload(m,seat,bonus)
    return {match_id=m,player_id=seat,outcome='loss',reason='all_down',ticks=300,
        kills=7,personal_kills=seat,level=2,xp=1,total_xp=11,seal_success=bonus}
end
local function same_money(a,id,balance,revision)
    local p=a.profile(id);assert(p.balance==balance and p.revision==revision)
end
local function expect_event(r,pattern)
    for _,line in ipairs(r.events) do if line:find(pattern,1,true) then return end end
    error('missing '..pattern)
end
local function interrupted(m,bonus,explicit)
    local writer=room({101,202});assert(writer.load() and writer.s.reserve_match(m))
    writer.online[2]=false
    local p1=payload(m,1,bonus)
    local left=not explicit and payload(m,2,bonus) or nil
    local before=copy(disk['202'])
    assert(writer.s.seal_match(m,{[1]=p1,[2]=left}))
    assert(writer.s.settle(1,p1));assert(writer.s.ack_match(m,1))
    assert(json.encode(before)==json.encode(disk['202']),'offline private archive was changed')
    return writer
end
local m=match(1)
interrupted(m,false)
local solo=room({202});assert(solo.load());same_money(solo,1,0,0)
expect_event(solo,'code=awaiting_witness')
assert(solo.s.snapshot(1).handoff_status=='awaiting_witness')
local stranger=room({101,303});assert(stranger.load());same_money(stranger,2,0,0)
local reunion=room({202,101});assert(reunion.load())
same_money(reunion,1,40,1);same_money(reunion,2,40,1)
assert(reunion.s.snapshot(1).handoff_status==nil)
expect_event(reunion,'action=recover seat=1 origin=2')
local again=room({202,101});assert(again.load());same_money(again,1,40,1);same_money(again,2,40,1)
print('choice loss: claimant alone 0; stranger 0; claimant rejoined in seat 1, 40 once')
m=match(2)
interrupted(m,true)
local retry=room({101,202});retry.controls.block_head='202';assert(not retry.load())
same_money(retry,2,40,1)
local crash=room({101,202});crash.controls.block_ack='202';assert(crash.load())
same_money(crash,2,140,2)
local replay=room({202,101});assert(replay.load())
same_money(replay,1,140,2);same_money(replay,2,140,2)
-- The claimant has no witness before reconnect. Preserve the sealed peer record
-- until the beneficiary's private participation token has been acknowledged.
expect_event(replay,'code=already_present')
print('seal loss: head failure -> retry, crash after credit -> replay only; balance 140, revision 2')
m=match(3)
interrupted(m,true,true)
local left=room({202,101});assert(left.load());same_money(left,1,140,2)
expect_event(left,'code=left_without_reward')
print('explicit quit: retired owner ticket without adding currency')
m=match(4)
local sealed=room({303,404});assert(sealed.load() and sealed.s.reserve_match(m))
local amounts={payload(m,1,false),payload(m,2,false)}
amounts[1].account_total=999999
assert(sealed.s.seal_match(m,amounts))
local owner=room({303});assert(owner.load());same_money(owner,1,40,1)
print('owner already saw terminal result: solo cold recovery uses domain payout, ignores supplied amount')
local bounded=room({501,502});assert(bounded.load())
bounded.controls.fail_upload=true
assert(not bounded.s.reserve_match(match(10)))
assert(bounded.s.reserve_match(match(10)))
for i=11,73 do assert(bounded.s.reserve_match(match(i))) end
local before=json.encode(disk['501'])
local ok,code=bounded.s.reserve_match(match(74))
assert(not ok and code=='handoff_full' and before==json.encode(disk['501']))
print('failed reservation upload retries; 64 unresolved tickets survive capacity limit')
local together=room({601,602});assert(together.load())
assert(together.s.reserve_match(match(80)))
local final={payload(match(80),1,false),payload(match(80),2,false)}
assert(together.s.seal_match(match(80),final))
assert(together.s.ack_match(match(80),1))
local partial_ok,_,holders=together.s.seal_match(match(80),final)
assert(partial_ok and holders[1] and holders[2])
local sealed_row=json.decode(disk['601'][journal]).matches[match(80)]
assert(sealed_row.grants.p1==nil and sealed_row.grants.p2.player_id==2)
print('duplicate terminal observation preserves already-acknowledged recipient')
local unfinished=room({701});assert(unfinished.load() and unfinished.s.reserve_match(match(90)))
local newroom=room({701});assert(newroom.load())
assert(next(json.decode(disk['701'][journal]).matches)==nil)
print('unfinished single-seat run retires at next cold login')
local staging=room({801,802});assert(staging.load())
staging.controls.block_journal='802'
assert(not staging.s.reserve_match(match(100)))
staging.online[2]=false
assert(staging.s.reserve_match(match(100)))
assert(json.decode(disk['801'][journal]).matches[match(100)].party.p2==nil)
print('partial reservation before departure permits the remaining party to start')
local half=room({901,902});assert(half.load() and half.s.reserve_match(match(101)))
half.controls.block_journal='901'
local have,_,who=half.s.seal_match(match(101),{payload(match(101),1,false),payload(match(101),2,false)})
assert(have and not who[1] and who[2])
local only=room({902});assert(only.load());same_money(only,1,40,1)
print('unavailable first seat did not prevent the second seat from sealing or recovering')
