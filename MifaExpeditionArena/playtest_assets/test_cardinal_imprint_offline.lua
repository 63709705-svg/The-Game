-- Cross-check each cast against actual HP on ten radial targets belonging to its lane.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true,6000)
local combat=f.c
combat.set_autocast(false)
local growth=require('mifa_progression').new(f.world,combat,{pace='tuned'})
local spell,imprint='SP_006','AU_013'
local ranks={0,1,3,6}
local centers={-3000,-1000,1000,3000}
local heroes,offers={},{}
for seat=1,4 do
    heroes[seat]=f:hero(seat,centers[seat],0)
    if seat==4 then
        combat.select_role(seat,'CH_002')
        assert(combat.apply_upgrade(heroes[seat],'SP_003'))
    end
    -- Seats 1 and 3 also qualify for two bomb imprints; seat 3 learns Cardinal last.
    if seat==1 or seat==3 then assert(combat.apply_upgrade(heroes[seat],'SP_009')) end
    if seat>1 then assert(combat.apply_upgrade(heroes[seat],spell)) end
end
growth.on_seal_success{round=f.r,tick=f.t,event='EV_002'}
growth.activate_pending()
for seat=1,4 do
    local state=growth.choice_state(seat)
    assert(state.offer_kind=='imprint' and state.kind=='event')
    local ids={}
    for _,card in ipairs(state.choices) do ids[#ids+1]=card.id end
    local options=table.concat(ids,',')
    if seat==1 then assert(options=='AU_077,AU_076,AU_007')
    elseif seat==4 then assert(options=='AU_014,AU_013,AU_044')
    else assert(options=='AU_014,AU_013,AU_007') end
    offers[seat]=state
end
local function choose(seat,source,card)
    local offer=offers[source]
    return growth.submit(seat,f.r,offer.batch_id,offer.reward_id,card,'ui')
end
assert(not choose(1,1,imprint) and not choose(2,3,imprint))
assert(choose(1,1,'AU_007'))
for seat=2,4 do assert(choose(seat,seat,imprint)) end
local accepted,reason=choose(2,2,imprint)
assert(accepted and reason=='already_submitted' and heroes[2].build[imprint]==1)
growth.on_seal_success{round=f.r,tick=f.t,event='EV_002'}
growth.activate_pending()
assert(not growth.paused() and #f:records('CHOICE_APPLIED')==4)

assert(combat.apply_upgrade(heroes[1],spell))
for seat,rank in ipairs(ranks) do
    for _=2,rank do assert(combat.apply_upgrade(heroes[seat],imprint)) end
    assert(combat.spell_stats(heroes[seat],spell).cardinal_projectiles==4+rank)
end
assert(not combat.preview_upgrade(heroes[4],imprint) and not combat.apply_upgrade(heroes[4],imprint))
assert(combat.apply_upgrade(heroes[2],'AU_014'))
local angles={0,90,180,270,45,225,135,315,22.5,202.5}
local targets,rays,repeat_shots={},{},{}
for seat,x in ipairs(centers) do
    targets[seat]={}
    for direction,angle in ipairs(angles) do
        local radians=math.rad(angle)
        targets[seat][direction]=f:enemy(x+400*math.cos(radians),400*math.sin(radians),2000)
    end
end
for seat,hero in ipairs(heroes) do
    rays[seat]=assert(combat.cast_spell(hero,spell))
    assert(#rays[seat]==4+ranks[seat])
    for direction,shot in ipairs(rays[seat]) do
        local radians=math.rad(angles[direction])
        assert(math.abs(shot.dx-math.cos(radians))<1e-6 and math.abs(shot.dy-math.sin(radians))<1e-6,
            ('P%d ray %d: direction %.8f, %.8f'):format(seat,direction,shot.dx,shot.dy))
        assert(shot.source==hero and shot.direction==direction and shot.damage==118 and shot.ordinal==1)
    end
end
assert(combat.cardinal.pending()==1)
-- Rank up after cast. The scheduled repeat still belongs to the original five-shot volley.
assert(combat.apply_upgrade(heroes[2],imprint))
f:step(3)
assert(#f:records('CARDINAL_VOLLEY')==4)
f:step(1)
local records=f:records('CARDINAL_VOLLEY')
assert(#records==5 and records[5].source=='2' and records[5].volley=='2' and records[5].directions=='5' and tonumber(records[5].tick)==4)
for _,shot in ipairs(combat.projectiles()) do
    if shot.ordinal==2 then
        assert(shot.source==heroes[2] and shot.damage==118 and shot.snapshot==rays[2][1].snapshot)
        repeat_shots[#repeat_shots+1]=shot
    end
end
assert(#repeat_shots==5 and combat.cardinal.pending()==0)
f:step(16)
for seat,rank in ipairs(ranks) do
    local volleys=seat==2 and 2 or 1
    for direction,target in ipairs(targets[seat]) do
        local hits=direction<=4+rank and volleys or 0
        assert(target.hits==hits and target.unit:get_hp()==2000-hits*118)
        if hits>0 then assert(rays[seat][direction].hit_actor==target) end
    end
    print(('MEASURE P%d rank=%d directions=%d volleys=%d hit_each=%d loss_each=%d'):format(
        seat,rank,4+rank,volleys,volleys,volleys*118))
end
for _,shot in ipairs(repeat_shots) do assert(shot.hit_actor==targets[2][shot.direction]) end
assert(#combat.projectiles()==0 and #combat.cast_spell(heroes[2],spell)==6)
print('PASS seal eligibility and owner isolation, three-choice pool, idempotent award, six-rank cap, four original axes, unique extra directions and cast-time repeat snapshot')
