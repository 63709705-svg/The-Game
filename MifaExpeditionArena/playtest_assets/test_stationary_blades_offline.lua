-- Four owners use the real seal, orbit sweep, damage resolver and HP records.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local spell,card_id='SP_002','AU_005'
local f=fixture(true)
local c=f.c
c.set_autocast(false)
local heroes,targets={},{}
for seat=1,4 do
    local x=-750+(seat-1)*500
    heroes[seat]=f:hero(seat,x,0)
    targets[seat]=f:enemy(x+120,0)
    if seat<4 then assert(c.apply_upgrade(heroes[seat],spell)) end
end
local hero,target=heroes[1],targets[1]
local moving=false
hero.unit.is_moving=function() return moving end
local function strike(seat,expected)
    local victim=targets[seat]
    local before=victim.unit:get_hp()
    local blade=assert(c.cast_spell(heroes[seat],spell))
    local loss=before-victim.unit:get_hp()
    assert(math.abs(loss-expected)<1e-6,('P%d actual=%g expected=%g'):format(seat,loss,expected))
    print(('MEASURE P%d rank=%d moving=%s loss=%g'):format(seat,heroes[seat].build[card_id] or 0,
        tostring(heroes[seat].unit:is_moving()),loss))
    return blade
end
strike(1,128)
f:step(40)

local growth=Progression.new(f.world,c,{pace='tuned'})
growth.on_seal_success({round=f.r,tick=f.t,event='EV_002'})
growth.activate_pending()
local offers={}
for seat=1,4 do
    local s=growth.choice_state(seat)
    assert(s.offer_kind=='imprint' and s.kind=='event')
    offers[seat]=s
    local brace
    for _,option in ipairs(s.choices) do if option.id==card_id then brace=option end end
    if seat==4 then
        assert(not brace and not growth.submit(seat,f.r,s.batch_id,s.reward_id,card_id,'ui'))
    else
        assert(brace and brace.spell_id==spell and brace.name=='驻锋' and brace.before==128 and brace.after==160)
    end
end
local function choose(seat,id)
    local s=offers[seat]
    return growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui')
end
assert(not growth.submit(2,f.r,offers[1].batch_id,offers[1].reward_id,card_id,'ui'))
assert(choose(1,card_id))
local accepted,reason=choose(1,card_id)
assert(accepted and reason=='already_submitted' and hero.build[card_id]==1)
for seat=2,4 do assert(choose(seat,'AU_007')) end
assert(not growth.paused() and c.apply_upgrade(heroes[4],spell))

local blade=strike(1,160)
for seat=2,4 do strike(seat,128) end
local hp=target.unit:get_hp()
c.set_paused(true)
moving=true
hero.unit.p=point(-750,5)
f:step(15)
assert(blade.age==0 and target.unit:get_hp()==hp)
c.set_paused(false)
f:step(21)
assert(hp-target.unit:get_hp()==128)
f:step(19)
print('PASS one seal selection, three independent teammates, no hits while paused, moving on the second lap restores 128')

-- The second orbit starts moving; stopping during its lifetime changes its next hit.
strike(1,128)
hp=target.unit:get_hp()
moving=false
f:step(40)
assert(hp-target.unit:get_hp()==160)
for rank=2,4 do
    local card=assert(c.preview_upgrade(hero,card_id))
    assert(card.before==128+32*(rank-1) and card.after==128+32*rank)
    assert(c.apply_upgrade(hero,card_id))
    strike(1,card.after)
    f:step(40)
end
assert(not c.preview_upgrade(hero,card_id) and not c.apply_upgrade(hero,card_id))
moving=true
strike(1,128)
f:step(40)
moving=false
for seat=2,4 do strike(seat,128) end
f:step(40)

hp=target.unit:get_hp()
assert(c.cast_spell(hero,'SP_003',target))
f:step(10)
assert(hp-target.unit:get_hp()==10)
print('PASS stops restore stationary damage, levels 1/2/3/4 hit for 160/192/224/256; cap, other spell, and all three allies isolated')
