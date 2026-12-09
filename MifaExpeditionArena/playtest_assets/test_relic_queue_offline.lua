local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local Progression=require 'mifa_progression'

local function room(order)
    local f=fixture(false)
    local heroes={f:hero(1),f:hero(2,-1400,0)}
    local g=Progression.new(f.world,f.c,{reward_order=order,card_roll=function() return 0 end,
        relic_pool={'RL_004','RL_005','RL_014'}})
    local serial=0
    local function chest(id) return g.on_chest_open({round=f.r,tick=f.t,id=id,opener=1}) end
    local function objective(id) g.on_event_success({round=f.r,tick=f.t,event=id}) end
    local function next_level(collide,defer_open)
        local before=g.state()
        for _=1,math.ceil((before.threshold-before.xp)/6) do
            serial=serial+1
            assert(g.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
        end
        f.t=(f.t//2+1)*2
        g.step(true)
        while g.orbs()[1].flight_remaining>1 do f.t=f.t+1;g.step(true) end
        f.t=f.t+1
        if collide then collide() end
        g.step(true)
        assert(g.state().level==before.level+1)
        if not defer_open then g.activate_pending() end
    end
    return f,heroes,g,chest,objective,next_level
end
local function pick(g,seat,s,option)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,option or s.choices[1].id,'ui',s.revision)
end
local function ids(s)
    local list={}
    for i,c in ipairs(s.choices) do list[i]=c.id end
    return table.concat(list,',')
end
local function denied(expected,ok,why) assert(not ok and why==expected,('expected %s, got %s'):format(expected,tostring(why))) end

local function priorities(order,expected)
    local f,h,g,chest,objective,next_level=room(order)
    next_level()
    for seat=1,2 do assert(pick(g,seat,g.choice_state(seat),'UG_006')) end
    while Build.spell_level(h[2].build,'SP_003')<6 do assert(Build.apply(h[2].build,'SP_003')) end
    next_level(function()
        assert(chest('priority'));objective('EV_002');objective('EV_002')
        denied('duplicate_chest',chest('priority'))
    end)
    local at=f.t
    local actual={}
    while g.paused() do
        local a,b=g.choice_state(1),g.choice_state(2)
        actual[#actual+1]=a.kind
        if a.kind=='level' then
            assert(pick(g,1,a,'SP_007'))
            local child=g.choice_state(1)
            assert(child.kind=='spell_upgrade' and child.batch_id==a.batch_id and child.reward_id==a.reward_id..'.special')
            assert(g.choice_state(2).reward_id==b.reward_id and pick(g,2,b,'SP_003'))
            assert(pick(g,1,child) and Build.spell_level(h[2].build,'SP_003')==7)
        else
            if a.reward_id then assert(pick(g,1,a)) end
            if b.reward_id then assert(pick(g,2,b)) end
        end
    end
    assert(table.concat(actual,',')==expected,table.concat(actual,','))
    assert(f.t==at and #f:records('RELIC_ACQUIRED')==2 and #f:records('ATTUNE_APPLIED')==1
        and #f:records('SPELL_UPGRADE_QUEUED')==1 and #f:records('CHOICE_APPLIED')==10)
    assert(h[1].build.relic_level==3 and h[2].build.relic_objectives==1 and Relics.armor(h[2].build)==10)
    for seat=1,2 do assert(#g.queue(seat)==0) end
    print('PASS same tick '..expected..'; own spell follow-up and newly earned attunement counted once, objective deduplicated')
end
priorities(nil,'level,event,relic,attune')
priorities({'event','level','attune','relic'},'event,level,attune,relic')
priorities({'relic','level','attune','event'},'relic,level,attune,event')

local f,h,g,chest,objective=room()
h[1].build.banish_allowance=1
local empty={}
f.world.on_choice_unavailable=function(seat,why,kind)
    assert(kind=='relic')
    empty[#empty+1]=seat..'/'..why
    g.activate_pending() -- No second panel or stolen queue head on a reentrant observer.
end
assert(chest('a'));g.activate_pending()
local a,b=g.choice_state(1),g.choice_state(2)
assert(a.chest_id=='a' and a.offer_kind=='relic' and ids(a)=='RL_004,RL_005,RL_014' and ids(b)==ids(a))
denied('wrong_reward',pick(g,2,a,'RL_005'))
assert(g.banish(1,a.round,a.batch_id,a.reward_id,a.revision,'RL_004'))
denied('stale_offer',pick(g,1,a,'RL_005'))
a=g.choice_state(1)
assert(a.banishes==0 and ids(a)=='RL_005,RL_014')
assert(pick(g,1,a,'RL_005') and pick(g,2,b,'RL_004'))
local replay,why=pick(g,1,a,'RL_005');assert(replay and why=='already_submitted' and #f:records('RELIC_ACQUIRED')==2)
assert(g.has_relic(1,'RL_005') and not g.has_relic(1,'RL_004') and g.has_relic(2,'RL_004'))
assert(chest('c') and chest('b'));g.activate_pending()
local s=g.choice_state(1)
assert(s.chest_id=='b' and ids(s)=='RL_014' and ids(g.choice_state(2))=='RL_005,RL_014')
assert(pick(g,1,s) and pick(g,2,g.choice_state(2),'RL_005'))
s=g.choice_state(1)
assert(s.chest_id=='c' and s.active and not s.reward_id and ids(g.choice_state(2))=='RL_014')
assert(g.queue(2)[1].chest_id=='c' and pick(g,2,g.choice_state(2)))
assert(#empty==1 and empty[1]=='1/filtered_empty')
assert(chest('d'));g.activate_pending()
assert(not g.paused() and table.concat(empty,',')=='1/filtered_empty,1/filtered_empty,2/relic_empty' and #f:records('RELIC_ACQUIRED')==5)
denied('duplicate_chest',chest('d'))
denied('stale_chest',g.on_chest_open({round=f.r,tick=f.t-1,id='late'}))
denied('wrong_round',g.on_chest_open({round=f.r+1,tick=f.t,id='old'}))
denied('invalid_chest',g.on_chest_open({round=f.r,tick=f.t,id=''}))
assert(#g.queue(1)==0 and #g.queue(2)==0)
print('PASS four chests in stable order: three cards, own/ban filtering, one empty seat, all empty, replay, stale/foreign claims and reentrant notice')
g.finish_round()
denied('round_ended',chest('old'))
f.r=f.r+1
for _,hero in ipairs(h) do hero.round=f.r end
g.reset()
assert(not g.has_relic(1,'RL_005') and not g.has_relic(2,'RL_004') and Relics.armor(h[1].build)==0)
denied('wrong_round',pick(g,1,a,'RL_005'))
assert(chest('a'));g.activate_pending()
b=g.choice_state(2)
g.leave_seat(2)
denied('offline',pick(g,2,b))
assert(#g.queue(2)==0 and pick(g,1,g.choice_state(1),'RL_004') and not g.paused())
assert(#f:records('RELIC_ACQUIRED')==6 and g.has_relic(1,'RL_004') and not g.has_relic(2,'RL_004'))
print('PASS old session closed, fresh round opens same physical ID with fresh inventory and ban list; disconnected seat forfeits its claim')

local many,_,multi,mchest,mevent=room()
for i=1,5 do
    assert(multi.on_enemy_death({id=200+i,kind='EN_005',team='enemy',round=many.r,life=1,death_recorded=true},0,0))
end
many.t=2;multi.step(true)
while multi.orbs()[1].flight_remaining>1 do many.t=many.t+1;multi.step(true) end
assert(mchest('previous_tick'))
many.t=many.t+1;mevent('EV_002');assert(mchest('same_tick'))
multi.step(true);multi.activate_pending()
local order={}
local seq=0
while multi.paused() do
    local first=multi.choice_state(1)
    order[#order+1]=first.batch_id
    assert(first.seq>seq);seq=first.seq
    for seat=1,2 do
        local state=multi.choice_state(seat)
        assert(pick(multi,seat,state,state.kind=='level' and state.level==3 and 'SP_003' or nil))
    end
end
assert(table.concat(order,',')=='r1.chest.previous_tick,r1.level2,r1.level3,r1.EV_002,r1.chest.same_tick')
assert(#many:records('CHOICE_APPLIED')==10 and #many:records('RELIC_ACQUIRED')==4)
print('PASS previous-tick chest before two levels earned on the following tick; same-tick event and chest follow levels 2 and 3, ten unique awards')

local terminal,_,tg,tchest,tevent,tlevel=room()
tlevel(function() assert(tchest('deadline'));tevent('EV_002') end,true)
assert(#terminal:records('XP_REWARD_QUEUED')==2 and #terminal:records('CHOICE_OPEN')==0)
tg.finish_round();tg.activate_pending()
assert(not tg.paused() and tg.state().level==2 and #tg.queue(1)==0 and #terminal:records('CHOICE_OPEN')==0
    and #terminal:records('CHOICE_APPLIED')==0)
print('PASS terminal tick records earned level before settlement and cancels the unopened upgrade, event and chest')
