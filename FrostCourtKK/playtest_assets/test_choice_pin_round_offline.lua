-- Production queue and draw code. Two extra test redraws exercise fixed-card persistence.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local f=fixture(false)
local heroes={f:hero(1),f:hero(2,-1400,0)}
heroes[1].build.pin_allowance=1
heroes[1].build.reroll_allowance=2
local g=require('mifa_progression').new(f.world,f.c,{pace='tuned',card_roll=function()return 0 end})
local serial=0
local function earn(level)
    while g.state().level<level do
        serial=serial+1
        local orb=assert(g.on_enemy_death({id=serial+100,round=f.r,kind='EN_005',team='enemy',life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(g.try_pickup(orb.id,1))
        while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
    end
    g.activate_pending()
end
local function act(which,seat,s,card)
    return g[which](seat,s.round,s.batch_id,s.reward_id,s.revision,card)
end
local function choose(seat,s,card)
    return g.submit(seat,s.round,s.batch_id,s.reward_id,card or s.choices[1].id,'ui',s.revision)
end
local function restart()
    f.r=f.r+1
    g.reset()
    for _,h in ipairs(heroes) do h.round=f.r end
end
local function compare_options(a,b)
    assert(#a.choices==#b.choices)
    for i,c in ipairs(a.choices) do assert(c.id==b.choices[i].id and c.tier==b.choices[i].tier) end
end
earn(2)
local original,peer=g.choice_state(1),g.choice_state(2)
local slot=2
local fixed=original.choices[slot]
local ok,why=act('pin',2,peer,peer.choices[1].id)
assert(not ok and why=='insufficient');compare_options(peer,g.choice_state(2))
assert(act('pin',1,original,fixed.id))
ok,why=act('pin',1,original,fixed.id);assert(not ok and why=='stale_offer')
for draw=1,2 do
    local before=g.choice_state(1)
    assert(before.choices[slot].pinned and before.pins==0)
    assert(act('reroll',1,before))
    local s=g.choice_state(1)
    assert(s.rerolls==2-draw and s.pins==0 and s.pinned==fixed.id and s.choices[slot].pinned)
    assert(s.choices[slot].id==fixed.id and s.choices[slot].tier==fixed.tier)
    assert(s.choices[1].id~=s.choices[2].id and s.choices[2].id~=s.choices[3].id and s.choices[1].id~=s.choices[3].id)
    assert(s.revision==before.revision+1 and s.remaining_ticks==original.remaining_ticks)
    compare_options(peer,g.choice_state(2))
end
assert(choose(1,g.choice_state(1),fixed.id) and choose(2,peer))
assert(not g.paused() and #f:records('CHOICE_PINNED')==1 and #f:records('CHOICE_REROLLED')==2)
print(('PASS ordinary level 2: two paid redraws kept slot %d %s tier %s, no duplicate, unchanged peer/deadline, fixed card selected'):format(slot,fixed.id,fixed.tier))
restart()
earn(2)
local s=g.choice_state(1)
assert(not s.pinned and s.rerolls==2 and s.pins==1)
ok,why=act('pin',1,original,fixed.id);assert(not ok and why=='wrong_round')
assert(choose(1,s) and choose(2,g.choice_state(2)))
earn(3)
s=g.choice_state(1)
local found
for _,card in ipairs(s.choices) do if card.id=='SP_003' then found=card end end
assert(found and found.category=='spell_level')
assert(act('pin',1,s,found.id))
local before=g.choice_state(1)
heroes[1].build.SP_003=Build.max_spell_level
g.control_step()
local after=g.choice_state(1)
assert(not after.pinned and after.pins==0 and after.rerolls==2 and after.revision==before.revision+1)
for _,card in ipairs(after.choices) do assert(card.id~='SP_003' and not card.pinned) end
ok,why=choose(1,before,found.id);assert(not ok and why=='stale_offer')
assert(after.remaining_ticks==before.remaining_ticks-1)
print('PASS next round restores personal pin; control tick removes capped spell, fills available cards, keeps 2 redraws; old click rejected')
