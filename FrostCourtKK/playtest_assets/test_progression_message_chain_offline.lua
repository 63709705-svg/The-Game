local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
f.world.run='progression_trace'
local hero=f:hero(1)
local g=(require 'mifa_progression').new(f.world,f.c,{card_roll=function() return 0 end})
local function casualty(id,life,kind)
    return {id=id,life=life,kind=kind,round=f.r,team='enemy',death_recorded=true}
end
local function redeliver(actor)
    local detached=casualty(actor.id,actor.life,actor.kind)
    local result,why=g.on_enemy_death(detached,0,0)
    assert(not result and why=='already_dropped')
end
local function death(id,life)
    return ('death.enemy.%d.l%d'):format(id,life)
end
local function collect(actor)
    local parent=death(actor.id,actor.life)
    local orb=assert(g.on_enemy_death(actor,0,0,parent))
    assert(orb.parent_message_id==parent and actor.xp_orb_id==orb.id)
    redeliver(actor)
    assert(#g.orbs()==1)
    hero.unit.p=f.world.point(orb.x,orb.y)
    f.t=f.t+1
    assert(g.try_pickup(orb.id,1))
    assert(#g.orbs()==0 and not g.try_pickup(orb.id,1))
    redeliver(actor)
    return orb
end
local function choose(state,option)
    return g.submit(1,state.round,state.batch_id,state.reward_id,option,'ui',state.revision)
end

local actor=casualty(501,1,'EN_001')
local first=collect(actor)
-- A reused actor keeps its previous xp_orb_id. Its next life still owns exactly one new shard.
actor.life=2
local second=collect(actor)
assert(second.id~=first.id and g.state().total==8)
redeliver(casualty(501,1,'EN_001'))
hero.build.common_bonuses={UG_012=200}
local big=casualty(502,1,'EN_005')
local spawn_calls=0
f.world.on_orb_spawn=function()
    spawn_calls=spawn_calls+1
    assert(spawn_calls==1)
    redeliver(big)
end
collect(big)
assert(g.state().level==3 and g.state().xp==1 and g.state().total==26 and #g.queue(1)==2)
local s=g.choice_state(1)
assert(s.level==2)
local option=s.choices[1].id
local apply=f.c.apply_upgrade
local calls=0
f.c.apply_upgrade=function(...)
    calls=calls+1
    assert(calls==1)
    local accepted,why=choose(s,option)
    assert(not accepted and why=='submitting')
    return apply(...)
end
assert(choose(s,option))
f.c.apply_upgrade=apply
assert(g.last_choice_message(1)=='choice.p1.q1' and g.last_choice_message(2)==nil)
local conflict,why=choose(s,s.choices[2].id)
assert(not conflict and why=='already_submitted')
local next_offer=g.choice_state(1)
assert(next_offer.level==3 and choose(next_offer,'SP_007'))
local special=g.choice_state(1)
assert(special.kind=='spell_upgrade' and choose(special,special.choices[1].id))
local replay,reason=choose(s,option)
assert(replay and reason=='already_submitted' and g.last_choice_message(1)=='choice.p1.q2.special')
assert(#f:records('XP_ORB_DROP')==3 and #f:records('XP_PICKUP')==3 and #f:records('XP_TEAM')==3)
assert(#f:records('CHOICE_APPLIED')==3 and #f:records('XP_LEVEL')==2)

local chain_events={XP_ORB_DROP=true,XP_PICKUP=true,XP_TEAM=true,XP_LEVEL=true,XP_REWARD_QUEUED=true,
    CHOICE_APPLIED=true,SPELL_UPGRADE_QUEUED=true}
local visited={}
for _,row in ipairs(f.events) do
    if chain_events[row.event] then
        assert(row.message_id and row.match_id=='progression_trace.r1' and not visited[row.message_id])
        if row.event~='XP_ORB_DROP' then assert(visited[row.parent_message_id],row.message_id) end
        visited[row.message_id]=row
    end
end
local function edge(id,kind,parent)
    local row=assert(visited[id],id)
    assert(row.event==kind and row.parent_message_id==parent,id)
    return row
end
edge('drop.e502.l1','XP_ORB_DROP',death(502,1))
edge('pickup.e502.l1','XP_PICKUP','drop.e502.l1')
local credit=edge('xp.e502.l1','XP_TEAM','pickup.e502.l1')
assert(credit.level=='3' and credit.xp=='1' and credit.gained=='18')
assert(credit.previous_xp_message_id=='xp.e501.l2')
assert(visited['xp.e501.l2'].previous_xp_message_id=='xp.e501.l1')
assert(visited['xp.e501.l1'].previous_xp_message_id==nil)
for i=1,2 do
    edge('level.'..(i+1),'XP_LEVEL','xp.e502.l1')
    edge('reward.p1.q'..i,'XP_REWARD_QUEUED','level.'..(i+1))
    edge('choice.p1.q'..i,'CHOICE_APPLIED','reward.p1.q'..i)
end
edge('reward.p1.q2.special','SPELL_UPGRADE_QUEUED','choice.p1.q2')
edge('choice.p1.q2.special','CHOICE_APPLIED','reward.p1.q2.special')
assert(visited['choice.p1.q1'].previous_choice_message_id==nil)
assert(visited['choice.p1.q2'].previous_choice_message_id=='choice.p1.q1')
assert(visited['choice.p1.q2.special'].previous_choice_message_id=='choice.p1.q2')

g.finish_round()
assert(g.last_choice_message(1)=='choice.p1.q2.special')
f.world.on_orb_spawn=nil
f.c.clear()
f.r=2
g.reset()
hero=f:hero(1)
assert(g.last_choice_message(1)==nil)
assert(not g.on_enemy_death(big,0,0) and not choose(s,option))
local fresh=casualty(big.id,big.life,big.kind)
fresh.death_message_id=death(fresh.id,fresh.life)
local renewed=assert(g.on_enemy_death(fresh,0,0))
assert(renewed.id=='r2.e502.l1' and renewed.parent_message_id==fresh.death_message_id)
hero.unit.p=f.world.point(renewed.x,renewed.y)
f.t=f.t+1
assert(g.try_pickup(renewed.id,1))
local credits=f:records('XP_TEAM')
assert(#credits==4 and credits[4].match_id=='progression_trace.r2' and credits[4].previous_xp_message_id==nil)
print('PROGRESSION_TRACE PASS drops=3 credits=3 crossed_levels=2 seat_choices=3 replay_conflict=1 reentrant_submit=1 round_reset=1')
