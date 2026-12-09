local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true,9000)
local combat=f.c
combat.set_autocast(false)
local growth=require('mifa_progression').new(f.world,combat,{pace='tuned'})
local spell,imprint='SP_008','AU_021'
local heroes,centers={}, {-6000,-2000,2000,6000}
for seat,x in ipairs(centers) do
    heroes[seat]=f:hero(seat,x,0)
    if seat==2 then assert(combat.apply_upgrade(heroes[seat],'SP_009')) end
    if seat>1 then assert(combat.apply_upgrade(heroes[seat],spell)) end
end
local function close_to(actual,expected)
    assert(math.abs(actual-expected)<.005,('%.4f expected %.4f'):format(actual,expected))
end
local function open_reward(event)
    local fact={event=event,round=f.r,tick=f.t}
    if event=='EV_002' then growth.on_seal_success(fact) else growth.on_event_success(fact) end
    growth.activate_pending()
    local states={}
    for seat=1,4 do
        local state=growth.choice_state(seat)
        assert(state.kind=='event' and state.offer_kind=='imprint' and state.event==event)
        states[seat]=state
    end
    return states
end
local function offered(state,id)
    for _,card in ipairs(state.choices) do if card.id==id then return card end end
end
local function choose(seat,state,id)
    return growth.submit(seat,f.r,state.batch_id,state.reward_id,id,'ui')
end
local seal=open_reward('EV_002')
assert(not offered(seal[1],imprint) and not choose(1,seal[1],imprint))
assert(not choose(4,seal[2],imprint))
for seat=2,4 do
    local card=assert(offered(seal[seat],imprint))
    assert(card.spell_id==spell and card.before==201 and card.after_rank==1 and card.percent==35)
    close_to(card.after,271.35)
end
for seat=1,4 do assert(choose(seat,seal[seat],seat==2 and imprint or 'AU_007')) end
local accepted,reason=choose(2,seal[2],imprint)
assert(accepted and reason=='already_submitted')
assert(combat.apply_upgrade(heroes[1],spell))
local spores=open_reward('EV_001')
assert(not offered(spores[2],imprint) and not choose(2,spores[2],imprint))
for seat=1,4 do
    local offer=spores[seat]
    local card
    if seat==4 then card=assert(offered(offer,imprint))
    else for _,choice in ipairs(offer.choices) do if choice.id~=imprint and choice.id~='AU_020' then card=choice;break end end end
    assert(choose(seat,offer,assert(card).id))
end
growth.on_event_success{event='EV_001',round=f.r,tick=f.t}
growth.on_seal_success{event='EV_002',round=f.r,tick=f.t}
growth.activate_pending()
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==8)

local sets,casts={},{}
for seat,x in ipairs(centers) do
    local near=f:enemy(x+200,0,9000)
    near.unit:set_hp(900) -- Highest max HP, lowest current HP.
    local far=f:enemy(x+1300,0,1800) -- Lower ID wins the equal-HP tie despite being farther away.
    local equal=f:enemy(x+650,0,1800)
    local outside=f:enemy(x-1300.01,0,12000)
    local immune=f:enemy(x-300,0,15000)
    immune.unit.flags['无敌']=true
    sets[seat]={near=near,far=far,equal=equal,outside=outside,immune=immune}
end
for seat,hero in ipairs(heroes) do
    local hunt=seat==2 or seat==4
    assert((hero.build[imprint] or 0)==(hunt and 1 or 0))
    if hunt then assert(not combat.preview_upgrade(hero,imprint) and not combat.apply_upgrade(hero,imprint)) end
    local cast=assert(combat.cast_spell(hero,spell))
    casts[seat]=cast
    assert(cast.target==(hunt and sets[seat].far or sets[seat].near) and cast.source==hero and cast.radius==120)
    close_to(combat.spell_stats(hero,'SP_003').damage,10)
end
f:step(11)
for _,cast in ipairs(casts) do assert(cast.age==11 and cast.hits==0 and not cast.ended) end
f:step(1)
for seat,lane in ipairs(sets) do
    local hunt=seat==2 or seat==4
    local near_loss,far_loss=900-lane.near.unit:get_hp(),1800-lane.far.unit:get_hp()
    close_to(near_loss,hunt and 0 or 201)
    close_to(far_loss,hunt and 271.35 or 0)
    assert(casts[seat].ended=='landed' and casts[seat].hits==1)
    assert(lane.equal.hits==0 and lane.outside.hits==0 and lane.immune.hits==0)
    print(('MEASURE P%d imprint=%d target=%s impact_tick=%d near_loss=%.2f far_loss=%.2f'):format(
        seat,hunt and 1 or 0,hunt and 'high_current_hp' or 'nearest',f.t,near_loss,far_loss))
end

local hero,lane,x=heroes[2],sets[2],centers[2]
lane.far.unit:set_hp(1800)
local cast=assert(combat.cast_spell(hero,spell))
assert(cast.target==lane.far and cast.x==x+1300)
f:step(5)
lane.far.unit.p=point(x-700,0)
local replacement=f:enemy(cast.x,cast.y,2000)
local challenger=f:enemy(x+550,0,30000)
assert(combat.apply_upgrade(hero,'UG_006'))
f:step(6)
assert(cast.age==11 and replacement.hits==0 and challenger.hits==0)
f:step(1)
assert(cast.hits==1 and cast.ended=='landed' and replacement.hits==1 and challenger.hits==0)
close_to(2000-replacement.unit:get_hp(),271.35)
close_to(lane.far.unit:get_hp(),1800)
local newer=assert(combat.cast_spell(hero,spell))
assert(newer.target==challenger)
close_to(newer.damage,291.45)
f:step(12)
close_to(30000-challenger.unit:get_hp(),291.45)
print('PASS EV_002 and EV_001 owner awards, duplicate and capped picks, current HP and stable ID ties, range boundary, untargetable enemies, fixed impact point, replacement damage and next cast snapshot')
