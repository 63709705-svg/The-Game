-- Exercise real account migration, native reward semantics and the three generation paths.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local Build=require 'mifa_spell_build'
local json=require 'y3.tools.json'
local function copy(t)return json.decode(json.encode(t)) end
local function player(i)return {get_id=function()return i end} end
local players={player(1),player(2),player(3)}
local ns='T'..('c'):rep(32)..'QA'
local target='RL_015'
local defs={
    {id='TEST_META_A',version=1,event='objective_completed',target=1,relic=target},
    {id='TEST_META_B',version=1,event='EV_002',target=1,relic=target},
}
local fact={'objective_completed','EV_002'}
local ram,disk,fault,writes={}, {}, nil,0
local function key(p,k)return p:get_id()..'/'..k end
local backend={}
function backend.read(p,k)return ram[key(p,k)] end
function backend.write(p,k,raw)
    if fault=='write' then error('fixture write failed') end
    if fault=='deliver' then
        local state=json.decode(raw)
        if state.relic_unlocks and state.relic_unlocks[target] and not state.relic_award_pending then
            error('fixture stopped between durable completion and delivery')
        end
    end
    writes=writes+1
    ram[key(p,k)]=raw
end
function backend.upload() if fault=='upload' then error('fixture upload failed') end;disk=copy(ram) end
local function expect(want,ok,code,p)
    assert(code==want,('expected %s got %s'):format(want,tostring(code)))
    return ok,p
end
local function open(i,rules,space)return Account.open(players[i],backend,space or ns,rules) end
assert(Account.seed_legacy(players[1],ns,{balance=320,rank=1,hunt_unlocked=true,paid={['old.r5']=true}},backend))
local a=open(1,defs)
local raw=backend.read(players[1],a.key)
local ok,p=expect('migrated',a.load())
assert(ok and p.balance==320 and p.rank==1 and p.hunt_unlocked and backend.read(players[1],a.backup_key)==raw)
assert(a.locked_relics(p)[target] and open(1).locked_relics(p)==nil)
local oldwrites=writes
ok=expect('unmatched',a.quest_event('irrelevant',{'EV_900'}));assert(ok and oldwrites==writes)

fault='deliver'
ok=expect('write_failed',a.quest_event('round7.objective2',fact));assert(not ok)
local between=json.decode(disk[key(players[1],a.key)])
assert(between.revision==1 and between.relic_award_pending and not between.relic_unlocks[target])
assert(between.relic_quests.TEST_META_A.completed and between.relic_quests.TEST_META_B.completed)
assert(#between.last_op.receipt.completed==2 and #between.last_op.receipt.granted==1)
-- New player handle, only durable data, and the definition removed: finish exactly the previously owed award.
fault=nil;ram=copy(disk);players[1]=player(1)
ok,p=expect('loaded',open(1).load());assert(ok and p.relic_unlocks[target] and p.revision==1 and p.balance==320)
a=open(1,defs)
ok,p=expect('already_present',a.quest_event('round7.objective2',{'EV_002','objective_completed','EV_002'}))
assert(ok and #p.receipt.granted==1 and p.receipt.granted[1]==target and p.revision==1)
ok,p=expect('unchanged',a.quest_event('new.fact',fact));assert(ok and #p.receipt.granted==0 and p.revision==1)
ok=expect('conflict',a.quest_event('round7.objective2',{'EV_002'}));assert(not ok)
assert(a.buy('round7.objective2',1,'prepare','RS_001'))
ok,p=expect('already_present',a.quest_event('round7.objective2',fact))
assert(ok and p.revision==2 and p.balance==170 and p.rank==2 and p.relic_unlocks[target])
assert(backend.read(players[1],a.backup_key)==raw)
print('PASS v1 backup, old balance/rank/hunt. Two independent routes both completed, one RL_015 delivered at revision 1. Fresh handle recovered a delivery failure from the durable receipt after rules removal. Reversed/duplicate names, other-route replay, later purchase and historical replay verified.')

-- Two distinct facts delivered in one control tick create two task receipts, one output entitlement.
for first=1,2 do
    local two=open(2,defs,ns..'T'..first)
    local other=3-first
    ok,p=expect('submitted',two.quest_event('tick18.a',{fact[first]}))
    assert(ok and p.revision==1 and #p.receipt.completed==1 and #p.receipt.granted==1)
    ok,p=expect('submitted',two.quest_event('tick18.b',{fact[other]}))
    assert(ok and p.revision==2 and #p.receipt.completed==1 and #p.receipt.granted==0)
    ok,p=expect('already_present',two.quest_event('tick18.a',{fact[first]}))
    assert(ok and p.revision==2 and p.relic_unlocks[target])
end
print('PASS two separate arrivals in either order with no clock advance: both task completions persisted, grant counts 1 then 0; replay left revision 2.')

local vspace=ns..'V'
local staged={{id='TEST_PROGRESS',version=1,event='EV_001',target=2,relic='RL_012'}}
local v=open(1,staged,vspace)
ok,p=expect('submitted',v.quest_event('fact1',{'EV_001'}))
assert(ok and p.relic_quests.TEST_PROGRESS.progress==1 and not p.relic_quests.TEST_PROGRESS.completed and not p.relic_unlocks.RL_012)
ok,p=expect('already_present',v.quest_event('fact1',{'EV_001'}));assert(ok and p.revision==1)
local newversion=copy(staged);newversion[1].version=2
ok=expect('quest_version_conflict',open(1,newversion,vspace).quest_event('fact2',{'EV_001'}));assert(not ok)
staged[1].name='new display name'
ok,p=expect('submitted',open(1,staged,vspace).quest_event('fact2',{'EV_001'}))
assert(ok and p.relic_quests.TEST_PROGRESS.progress==2 and p.relic_unlocks.RL_012)
print('PASS stable quest ID preserved partially completed progress after a name change. Repeated fact did not advance progress, unmatched content version without migration rejected, final fact unlocked RL_012 once.')

local f=fixture(false)
local heroes={f:hero(1,0,0),f:hero(2,400,0),f:hero(3,800,0)}
local phase='prepare'
local online={true,true,true}
local session=Session.new{backend=backend,profile_key=ns,relic_quests=defs,phase=function()return phase end,
    roster=function()return {1,2,3} end,online=function(i)return online[i] end,player=function(i)return players[i] end,
    hero=function(i)return heroes[i] end,stats=function(h)return Build.stats(h.build) end,record=f.world.record}
session.prepare();session.step();session.step();assert(session.ready());session.depart()
assert(not heroes[1].build.locked_relics and heroes[2].build.locked_relics[target] and heroes[3].build.locked_relics[target])
assert(heroes[2].build.locked_relics~=heroes[3].build.locked_relics)
phase='battle'
local mode='chest'
local g=Progression.new(f.world,f.c,{relic_roll=function(lo,hi)
    if mode=='extra' or mode=='bonus' then return lo end
    return hi==4 and lo or hi
end})
f.world.request_extra_chest=function()return true,'reserved' end
local function chest(name,parent)
    assert(g.on_chest_open{round=f.r,tick=f.t,id=name,opener=1,source=parent and 'extra' or 'natural',parent_id=parent})
    g.activate_pending()
end
local function check_pools(kind,name)
    local n=0
    for _,r in ipairs(f:records(kind)) do
        if r.chest==name then
            n=n+1
            assert(((','..r.pool..','):find(','..target..',',1,true)~=nil)==(r.player=='1'))
        end
    end
    assert(n==3)
end
chest('natural');check_pools('RELIC_POOL','natural')
mode='bonus'
for i=1,3 do
    local st=g.choice_state(i)
    assert(g.submit(i,st.round,st.batch_id,st.reward_id,'RL_016','ui',st.revision))
end
check_pools('RELIC_SCROLL_BONUS','natural')
mode='extra'
chest('additional','natural');check_pools('RELIC_POOL','additional')
for i=1,3 do
    local st=g.choice_state(i)
    if i>1 then
        local approved=g.submit(i,st.round,st.batch_id,st.reward_id,target,'ui',st.revision)
        assert(not approved)
    end
    assert(g.submit(i,st.round,st.batch_id,st.reward_id,i==1 and target or st.choices[1].id,'ui',st.revision))
end
assert(g.has_relic(1,target) and not g.has_relic(2,target) and not g.has_relic(3,target))
print('PASS P1 unlocked and P2/P3 locked in the same expedition: natural, renewal direct bonus and extra pools respect owner eligibility; P1 selected RL_015, both locked submissions refused.')

fault='write'
ok=expect('write_failed',session.quest_event(2,'session.fact',fact));assert(not ok)
ok=expect('queued',session.quest_event(2,'session.fact',{'EV_002','objective_completed'}));assert(not ok)
ok=expect('conflict',session.quest_event(2,'session.fact',{'EV_002'}));assert(not ok)
ok=expect('write_failed',session.quest_event(3,'leave.fact',fact));assert(not ok)
online[3]=false;fault=nil
for _=1,101 do session.retry_quest_events() end
assert(session.snapshot(2).profile.relic_unlocks[target] and session.snapshot(2).profile.revision==1)
assert(heroes[2].build.locked_relics[target] and not session.snapshot(3).profile.relic_unlocks[target])
ok,p=expect('already_present',session.quest_event(2,'session.fact',fact));assert(ok and p.revision==1)
phase='prepare';session.prepare();session.step();session.step();session.depart()
assert(not heroes[2].build.locked_relics and open(2,defs).load())
print('PASS transient write queued once, retried during play; another seat leaving received nothing. Mid-run access stayed frozen until departure after reloading the account.')
