-- Camp purchases through the actual UI/sync handler, isolated account heads and real four-seat pickup scans.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local f=fixture(false,6000)
local players,heroes,working,durable={},{},{},{}
local namespace='T'..('2'):rep(32)
local fail_upload
local function copy(t)
    local other={}
    for k,v in pairs(t) do other[k]=v end
    return other
end
for id=1,4 do
    heroes[id]=f:hero(id)
    players[id]=heroes[id].player
    players[id].get_id=function() return id end
    working[id],durable[id]={},{}
end
local backend={
    read=function(p,k) return working[p:get_id()][k] end,
    write=function(p,k,v) working[p:get_id()][k]=v end,
    upload=function(p)
        local id=p:get_id()
        if fail_upload==id then fail_upload=nil;error('simulated upload failure') end
        durable[id]=copy(working[id])
    end,
}
for _,row in ipairs({{1,140,1,true},{2,350,1,false},{4,100,0,true}}) do
    local id,wallet,rank,hunt=table.unpack(row)
    assert(Account.seed_legacy(players[id],namespace,{balance=wallet,rank=rank,hunt_unlocked=hunt,paid={}},backend))
end
local p2store=Account.open(players[2],backend,namespace)
assert(p2store.buy('prior.fengyan',1,'prepare'))
local head=Account.key(namespace)
assert(not durable[2][head]:find('pull_rank',1,true),'existing v2 profile should lack this field')
local phase='prepare'
local session=Session.new{roster=function() return {1,2,3,4} end,online=function() return true end,
    player=function(id) return players[id] end,hero=f.c.hero,stats=f.c.spell_stats,round=f.world.round,
    phase=function() return phase end,record=f.world.record,backend=backend,profile_key=namespace}
local function step_account(n) for _=1,n do session.step() end end
session.prepare();step_account(2)
for id=1,4 do assert(session.snapshot(id).profile.pull_rank==0) end
assert(session.snapshot(2).profile.rank==2 and session.snapshot(2).profile.balance==200)

local function round_state() return {phase=phase,round=f.r,host=1,match_id='pull.r'..f.r} end
local screen,click,receivers,packets=assert(loadfile('playtest_assets/camp_research_ui_fixture.lua'))()(players,session,round_state,f.world.record)
for id=1,4 do
    click(id,'research');click(id,'change_study')
    local s=screen(id)
    assert(s.heading=='引屑研' and s.first=='引屑研 0 / 1 级' and s.second:find('+20%',1,true))
    assert(s.buttons.buy.enabled==(id~=3))
end
local ok,reason=session.request(3,f.r,'buy_pull','poor',0)
assert(not ok and reason=='insufficient')
click(2,'buy')
local first_packet=packets[2]
receivers[2](first_packet,players[2]) -- same packet arrives while the first purchase is pending
step_account(7)
receivers[2](first_packet,players[2])
local bought=screen(2)
assert(bought.balance==100 and bought.rank==2 and bought.pull_rank==1 and bought.revision==2 and not bought.buttons.buy.enabled)
ok,reason=p2store.buy(first_packet.nonce,0,'prepare','RS_002')
assert(ok and reason=='already_present')
ok,reason=p2store.buy('prior.fengyan',1,'prepare')
assert(ok and reason=='already_present','the old study receipt must remain replayable')
ok,reason=p2store.buy('fresh.nonce',1,'prepare','RS_002')
assert(not ok and reason=='max_rank')

fail_upload=4
click(4,'buy');step_account(7)
local failed=screen(4)
assert(failed.status=='purchase_failed' and failed.balance==100 and failed.pull_rank==0 and not session.ready())
click(4,'retry_profile');step_account(7)
local recovered=screen(4)
assert(recovered.status=='ready' and recovered.balance==0 and recovered.pull_rank==1 and recovered.revision==1)
assert(session.ready())
phase='battle';session.depart()
for id,h in ipairs(heroes) do
    assert(h.build.permanent_pull_percent==(id%2==0 and 20 or 0))
    assert(h.build.permanent_rank==session.snapshot(id).profile.rank)
end
print('PASS camp pull rank 0 -> 1, each purchase 100 coins; old v1/v2 heads and damage ranks preserved, P2 replay and P4 failed upload/retry pay only once')

local origins={-3600,-1200,1200,3600}
local function probe(distances,expected,manual)
    local growth=Progression.new(f.world,f.c,{choices=false})
    local receipts,drops={},{}
    f.world.on_orb_remove=function(orb,why,id)
        if why=='pickup' then
            assert(drops[id].id==orb.id and receipts[id]==nil)
            receipts[id]=orb.amount
        end
    end
    for id=1,4 do
        local enemy={id=50+id,team='enemy',kind='EN_001',round=f.r,life=1,death_recorded=true}
        drops[id]=assert(growth.on_enemy_death(enemy,origins[id],0))
        heroes[id].unit.p=point(drops[id].x+distances[id],drops[id].y)
    end
    if manual then
        f.t=f.t+1
        for id=1,4 do assert(growth.try_pickup(drops[id].id,id)==expected[id]) end
    end
    for _=1,10 do f.t=f.t+1;growth.step() end
    for id=1,4 do assert((receipts[id]==4)==expected[id],('P%d distance %.3f'):format(id,distances[id])) end
end
probe({270,270,270,270},{false,true,false,true})
probe({240,288,240.01,288.01},{true,true,false,false},true)
probe({240.01,288.01,240,288},{false,false,true,true})
local card=assert(f.c.preview_upgrade(heroes[4],'UG_011',1))
assert(card.before==20 and card.after==28 and f.c.apply_upgrade(heroes[4],'UG_011',1))
probe({288,288.01,240.01,307.2},{false,false,false,true})
probe({270,288,270,307.21},{false,true,false,false},true)
print('PASS four separate 270 cm drops -> 0/1/0/1; radii 240/288/240/288 cm; research + common 8%: preview 20 -> 28%, 307.20 in, 307.21 out')

phase='prepare'
f.c.clear('reset')
f.r=f.r+1
for id=1,4 do
    working[id]=copy(durable[id])
    heroes[id]=f.c.register_hero{id=id,unit=unit(0,0),player=players[id]}
end
session.prepare();step_account(2)
local balances={140,100,0,0}
for id=1,4 do
    local p=session.snapshot(id).profile
    assert(p.pull_rank==(id%2==0 and 1 or 0) and p.balance==balances[id])
    assert(p.hunt_unlocked==(id==1 or id==4))
end
assert(session.snapshot(2).profile.rank==2 and session.snapshot(2).profile.revision==2)
session.depart()
probe({270,270,270,307.2},{false,true,false,false})
print('PASS fresh camp load restores wallet 140/100/0/0, damage and unlocks; next round retains the bought 20% without the prior common card')
