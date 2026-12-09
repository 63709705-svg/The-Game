local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true,6000)
local combat=f.c
combat.set_autocast(false)
local growth=require('mifa_progression').new(f.world,combat,{pace='tuned'})
local spell,imprint='SP_010','AU_022'
local ranks={0,1,3,6}
local heroes,offers,targets={},{},{}
for seat=1,4 do
    local x=2000*seat-5000
    heroes[seat]=f:hero(seat,x,0)
    targets[seat]=f:enemy(x-75,60,20000)
    if seat==1 or seat==3 then assert(combat.apply_upgrade(heroes[seat],'SP_009')) end
    if seat>1 then assert(combat.apply_upgrade(heroes[seat],spell)) end
end
growth.on_seal_success{round=f.r,tick=f.t,event='EV_002'}
growth.activate_pending()
for seat=1,4 do
    local state=growth.choice_state(seat)
    assert(state.offer_kind=='imprint')
    local seen={}
    for _,card in ipairs(state.choices) do seen[card.id]=true end
    assert((seen[imprint]==true)==(seat>1) and seen.AU_007 and #state.choices==3)
    offers[seat]=state
end
local function choose(seat,offer,id)
    return growth.submit(seat,f.r,offer.batch_id,offer.reward_id,id,'ui')
end
assert(not choose(1,offers[1],imprint) and not choose(2,offers[3],imprint))
assert(choose(1,offers[1],'AU_007'))
for seat=2,4 do assert(choose(seat,offers[seat],imprint)) end
local ok,reason=choose(2,offers[2],imprint)
assert(ok and reason=='already_submitted' and heroes[2].build[imprint]==1)
growth.on_seal_success{round=f.r,tick=f.t,event='EV_002'}
growth.activate_pending()
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==4)
assert(combat.apply_upgrade(heroes[1],spell))
for seat,rank in ipairs(ranks) do
    for _=2,rank do assert(combat.apply_upgrade(heroes[seat],imprint)) end
    assert(combat.spell_stats(heroes[seat],spell).familiars_per_cast==1+rank)
end
assert(not combat.preview_upgrade(heroes[4],imprint) and not combat.apply_upgrade(heroes[4],imprint))

local function cast(seat)
    local before=#combat.familiar.instances()
    local first=assert(combat.cast_spell(heroes[seat],spell))
    local instances=combat.familiar.instances()
    local pets={}
    for i=before+1,#instances do
        local pet=instances[i]
        assert(pet.source==heroes[seat] and pet.snapshot==first.snapshot and pet.age==0 and pet.body.alive)
        pets[#pets+1]=pet
    end
    assert(pets[1]==first and #pets==ranks[seat]+1)
    return pets
end
local cast_actions=0
local original_cast=f.world.actions.hero_cast
f.world.actions.hero_cast=function(source,id,...)
    if id==spell then cast_actions=cast_actions+1 end
    return original_cast(source,id,...)
end
local initial={}
for seat=1,4 do initial[seat]=cast(seat) end
assert(cast_actions==4 and #combat.familiar.instances()==14)
f:step(19)
for _,target in ipairs(targets) do assert(target.hits==0) end
f:step(1)
local receipts={}
for _,event in ipairs(f:records('FAMILIAR_HIT',spell)) do
    assert(not receipts[event.key] and tonumber(event.age)==20)
    receipts[event.key]=event
end
for seat,pets in ipairs(initial) do
    for _,pet in ipairs(pets) do
        local receipt=assert(receipts[pet.key])
        assert(tonumber(receipt.source)==seat and tonumber(receipt.target)==targets[seat].id)
        assert(not combat.resolve(receipt.hitkey,'spell',heroes[seat],targets[seat],128))
    end
    local loss=20000-targets[seat].unit:get_hp()
    assert(targets[seat].hits==#pets and loss==128*#pets)
    print(('MEASURE P%d rank=%d pets=%d first_attack_tick=%d target_loss=%d'):format(seat,ranks[seat],#pets,f.t,loss))
end

-- Overlapping full batches retain distinct positions, attack schedules and spell-level snapshots.
assert(combat.apply_upgrade(heroes[4],spell))
local second=cast(4)
cast(3)
assert(cast_actions==6 and #combat.familiar.instances()==25)
local positions={}
for _,pet in ipairs(combat.familiar.instances()) do
    local key=('%d/%g/%g'):format(pet.source.id,pet.offx,pet.offy)
    assert(not positions[key] and math.abs(pet.offx)<=175 and math.abs(pet.offy)<=175)
    positions[key]=true
end
assert(combat.leave_seat(3,'short_test') and #combat.familiar.instances()==17)
for _,pet in ipairs(initial[3]) do assert(pet.ended=='left' and not pet.body and not pet.flash) end
for _,pet in ipairs(combat.familiar.instances()) do assert(pet.source.id~=3 and pet.body.alive) end
f:step(19)
assert(targets[4].hits==7 and targets[3].hits==4)
f:step(1)
assert(targets[4].hits==21)
for i,pet in ipairs(initial[4]) do
    assert(pet.age==40 and pet.hits==2 and pet.damage==128)
    assert(second[i].age==20 and second[i].hits==1 and math.abs(second[i].damage-140.8)<.001)
end
f:step(47)
assert(#combat.familiar.instances()==17 and initial[4][1].age==87)
f:step(1)
for _,seat in ipairs({1,2,4}) do
    for _,pet in ipairs(initial[seat]) do assert(pet.ended=='expired' and pet.hits==4 and not pet.body) end
end
assert(targets[4].hits==49 and #combat.familiar.instances()==7 and second[1].age==68)
f:step(20)
assert(targets[4].hits==56 and #combat.familiar.instances()==0 and #f:records('FAMILIAR_END',spell)==25)
for _,pet in ipairs(second) do assert(pet.ended=='expired' and pet.hits==4 and not pet.body and not pet.flash) end
print('PASS P4 overlapped 7+7 summons, each batch expired at its own age 88. P3 departure removed its 8 summons only; per-owner positions and per-cast action counts verified.')
