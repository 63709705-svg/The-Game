-- Ordinary event completion publishes both its general and event-specific facts in one account receipt.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local Relics=require 'mifa_relics'
local f=fixture(false)
local heroes={f:hero(1),f:hero(2)}
local players={}
for i=1,2 do players[i]={get_id=function() return i end} end
local data={}
local function key(player,id) return player:get_id()..'/'..id end
local backend={
    read=function(player,id) return data[key(player,id)] end,
    write=function(player,id,raw) data[key(player,id)]=raw end,
    upload=function() end,
}
local phase='prepare'
f.world.run='objective_trial'
local config={
    backend=backend,profile_key='T'..('b'):rep(32)..'Obj',
    player=function(i) return players[i] end,roster=function() return {1,2} end,
    online=function() return true end,hero=function(i) return heroes[i] end,
    phase=function() return phase end,round=f.world.round,record=f.world.record,stats=f.c.spell_stats,
    relic_quests={
        {id='TEST_ANY_OBJECTIVE',version=1,target=1,event='objective_completed',relic='RL_015'},
        {id='TEST_SEAL_OBJECTIVE',version=1,target=1,event='EV_002',relic='RL_015'},
    },
}
local function enter()
    local session=Session.new(config)
    phase='prepare'
    session.prepare()
    session.step()
    session.step()
    assert(session.ready())
    session.depart()
    phase='battle'
    f.world.on_quest_event=session.quest_event
    return session
end
local s=enter()
assert(not Relics.preview(heroes[1].build,'RL_015',2) and not Relics.preview(heroes[2].build,'RL_015',2))
local g=Progression.new(f.world,f.c,{choices=false})
g.leave_seat(2)
g.on_event_success{round=f.r-1,tick=f.t,event='EV_002'}
g.on_event_success{round=f.r,tick=f.t+1,event='EV_002'}
assert(not s.snapshot(1).profile.relic_unlocks.RL_015)
local seal={round=f.r,tick=f.t,event='EV_002'}
g.on_seal_success(seal)
g.on_seal_success(seal)
local p=s.snapshot(1).profile
assert(p.relic_unlocks.RL_015 and p.relic_quests.TEST_ANY_OBJECTIVE.progress==1 and p.relic_quests.TEST_SEAL_OBJECTIVE.progress==1)
assert(p.relic_quests.TEST_ANY_OBJECTIVE.completed and p.relic_quests.TEST_SEAL_OBJECTIVE.completed)
assert(#p.receipt.granted==1 and p.receipt.granted[1]=='RL_015' and #p.receipt.completed==2)
assert(not s.snapshot(2).profile.relic_unlocks.RL_015)
assert(not Relics.preview(heroes[1].build,'RL_015',2)) -- Departure locks are frozen until the next departure.
local revision=p.revision
s=enter()
assert(s.snapshot(1).profile.revision==revision)
assert(Relics.preview(heroes[1].build,'RL_015',2) and not Relics.preview(heroes[2].build,'RL_015',2))
local ok,reason,replay=s.quest_event(1,'objective_trial.r1.EV_002',{'EV_002','objective_completed'})
assert(ok and reason=='already_present' and replay.revision==revision)
print('PASS real seal success: two enabled tasks completed in one account receipt, one unlock for P1; duplicate, stale and departed P2 gave no credit.')
print('PASS RL_015 stayed locked through the original departure. New account session: P1 eligible, P2 locked; replay of the same receipt kept the revision.')
