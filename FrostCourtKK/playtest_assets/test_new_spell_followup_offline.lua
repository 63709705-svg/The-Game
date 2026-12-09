local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'

local function room(expanded,count)
    local f=fixture(expanded)
    local heroes={}
    for seat=1,count do heroes[seat]=f:hero(seat,seat==1 and 0 or -1600,0) end
    local growth=Progression.new(f.world,f.c,{pace='tuned',card_roll=function() return 0 end})
    local serial=0
    local function earn(level,event)
        assert(not growth.paused())
        while growth.state().level<level do
            serial=serial+1
            local orb=assert(growth.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0))
            f.t=f.t+1
            assert(growth.try_pickup(orb.id,1))
            while #growth.orbs()>0 do f.t=f.t+1;growth.step(true) end
        end
        if event then growth.on_event_success({event=event,round=f.r,tick=f.t}) end
        growth.activate_pending()
        assert(growth.choice_state(1).level==level)
    end
    return f,heroes,growth,earn
end
local function pick(growth,seat,state,option)
    return growth.submit(seat,state.round,state.batch_id,state.reward_id,option,'ui')
end
local function child(growth,seat,parent,spell)
    local s=growth.choice_state(seat)
    assert(s.active and not s.submitted and s.kind=='spell_upgrade' and s.offer_kind==s.kind and s.spell_id==spell)
    assert(s.batch_id==parent.batch_id and s.reward_id==parent.reward_id..'.special' and #s.choices>=1 and #s.choices<=3)
    for _,c in ipairs(s.choices) do
        assert(c.spell_id==spell and c.category=='spell_upgrade' and Build.spell_upgrade_owner(c.id)==spell)
        assert(c.before<c.after and c.unit~='')
    end
    assert(growth.queue(seat)[1].id==s.reward_id)
    return s
end

local f,heroes,growth,earn=room(false,4)
earn(2)
for seat=1,4 do assert(pick(growth,seat,growth.choice_state(seat),'UG_008')) end
earn(3,'EV_002')
local parent={}
for seat=1,4 do parent[seat]=growth.choice_state(seat) end
local at=f.t
for _=1,parent[1].remaining_ticks-1 do growth.control_step() end
assert(pick(growth,1,parent[1],'SP_007'))
local one=child(growth,1,parent[1],'SP_007')
assert(one.remaining_ticks==parent[1].remaining_ticks and growth.choice_state(2).remaining_ticks==1)
assert(growth.queue(1)[2].kind=='event')
assert(not pick(growth,2,one,one.choices[1].id) and not pick(growth,1,one,'SP_013_DAMAGE'))
local ok,why=pick(growth,1,parent[1],'SP_007')
assert(ok and why=='already_submitted' and #f:records('SPELL_UPGRADE_QUEUED')==1)
assert(pick(growth,2,parent[2],'SP_003') and growth.choice_state(2).submitted)
assert(pick(growth,4,parent[4],'SP_013'))
child(growth,4,parent[4],'SP_013')
heroes[4].player.is_alive=function() return false end
growth.control_step()
assert(#growth.queue(4)==0 and heroes[4].departed)
local three=child(growth,3,parent[3],'SP_007') -- Parent timed out into a fresh personal offer.
assert(three.remaining_ticks==parent[3].remaining_ticks and three.reward_id~=one.reward_id)
assert(growth.choice_state(2).seconds==three.seconds and growth.choice_state(1).remaining_ticks==one.remaining_ticks-1)
local c=one.choices[1]
local starter=Build.stats(heroes[1].build,'SP_003').damage
assert(Build.stats(heroes[1].build,'SP_007')[c.stat]==c.before and pick(growth,1,one,c.id))
assert(Build.stats(heroes[1].build,'SP_007')[c.stat]==c.after and Build.spell_level(heroes[1].build,'SP_007')==1)
assert(Build.stats(heroes[3].build,'SP_007')[c.stat]==c.before and Build.stats(heroes[1].build,'SP_003').damage==starter)
local repeat_ok,repeat_why=pick(growth,1,one,c.id)
assert(repeat_ok and repeat_why=='already_submitted' and Build.stats(heroes[1].build,'SP_007')[c.stat]==c.after)
for _=1,three.remaining_ticks-1 do growth.control_step();assert(growth.paused()) end
assert(growth.choice_state(3).remaining_ticks==1)
growth.control_step()
assert(growth.choice_state(1).kind=='event' and f.t==at and #f:records('SPELL_UPGRADE_QUEUED')==3)
for seat=1,3 do
    local event=growth.choice_state(seat)
    assert(event.kind=='event' and pick(growth,seat,event,event.choices[1].id))
end
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==13)
print('PASS normal four-seat learn/hold, peer keeps its offer, duplicate and foreign receipts, disconnect, fresh child timeout and same-tick event')

local xf,xh,xg,xe=room(true,1)
local acquisitions={[3]={slot=2,rank=1},[13]={slot=3,rank=3},[20]={slot=4,rank=4}}
for level=2,20 do
    xe(level)
    local s=xg.choice_state(1)
    local wanted=acquisitions[level]
    local choice
    for _,card in ipairs(s.choices) do
        if (card.category=='new_spell')==(wanted~=nil) then choice=card;break end
    end
    assert(choice and pick(xg,1,s,choice.id),'no suitable card at level '..level)
    if wanted then
        local special=child(xg,1,s,choice.id)
        assert(#xh[1].build.slots==wanted.slot and choice.slot==wanted.slot and choice.after==wanted.rank)
        assert(pick(xg,1,special,special.choices[#special.choices].id))
        assert(#xh[1].build.slots==wanted.slot and Build.spell_level(xh[1].build,choice.id)==wanted.rank)
    end
    if xg.choice_state(1).kind=='attune' then
        local node=xg.choice_state(1)
        assert(pick(xg,1,node,node.choices[1].id))
    end
    assert(not xg.paused())
end
assert(#xf:records('SPELL_UPGRADE_QUEUED')==3)
print('PASS live expanded rewards at 3/13/20 preserve slot starting levels 1/3/4 through their personal follow-ups; no duplicate awards')

local ef,eh,eg,ee=room(false,2)
ee(2)
for seat=1,2 do assert(pick(eg,seat,eg.choice_state(seat),'UG_006')) end
ee(3)
local original=Build.spell_upgrade_options
Build.spell_upgrade_options=function(state,spell)
    if state==eh[1].build then return {} end
    return {original(state,spell)[1]}
end
local skipped=eg.choice_state(1)
assert(pick(eg,1,skipped,'SP_007') and eg.choice_state(1).submitted and #eg.queue(1)==0)
assert(#ef:records('CHOICE_UNAVAILABLE')==1 and Build.spell_level(eh[1].build,'SP_007')==1)
local other=eg.choice_state(2)
assert(pick(eg,2,other,'SP_013'))
local only=child(eg,2,other,'SP_013')
assert(#only.choices==1 and pick(eg,2,only,only.choices[1].id) and not eg.paused())
Build.spell_upgrade_options=original
ef.r=2;eg.reset()
assert(not pick(eg,2,only,only.choices[1].id) and not eg.paused())
print('PASS one valid card, empty personal pool retains acquisition, future batch intact, prior-round receipt rejected')
