-- Four seal recipients, four independent flight caps and actual HP loss in each lane.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local spell,imprint='SP_004','AU_011'
local f=fixture(true,6000)
local combat=f.c
combat.set_autocast(false)
local heroes,origins={}, {-3000,-1000,1000,3000}
for seat,x in ipairs(origins) do
    heroes[seat]=f:hero(seat,x,0)
    if seat>1 then assert(combat.apply_upgrade(heroes[seat],spell)) end
end
-- An owner who already qualified for a full three-choice seal keeps the two newest branches.
assert(combat.apply_upgrade(heroes[2],'SP_009'))
local p=Progression.new(f.world,combat,{pace='tuned'})
p.on_seal_success({round=f.r,tick=f.t,event='EV_002'})
p.activate_pending()
local offers={}
for seat=1,4 do
    local s=p.choice_state(seat)
    assert(s.kind=='event' and s.offer_kind=='imprint' and s.reward_id)
    offers[seat]=s
    local found,ids=nil,{}
    for _,card in ipairs(s.choices) do
        ids[#ids+1]=card.id
        if card.id==imprint then found=card end
    end
    if seat==1 then
        assert(not found and not p.submit(seat,f.r,s.batch_id,s.reward_id,imprint,'ui'))
    else
        assert(found and found.name=='续翎' and found.spell_id==spell and found.before==3 and found.after==4 and found.unit=='个')
    end
    if seat==2 then assert(table.concat(ids,',')=='AU_077,AU_076,AU_011') end
end
local function select_card(seat,id)
    local s=offers[seat]
    return p.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui')
end
assert(not p.submit(3,f.r,offers[2].batch_id,offers[2].reward_id,imprint,'ui'))
assert(select_card(1,'AU_007'))
for seat=2,4 do assert(select_card(seat,imprint)) end
local ok,reason=select_card(2,imprint)
assert(ok and reason=='already_submitted' and heroes[2].build[imprint]==1)
p.on_seal_success({round=f.r,tick=f.t,event='EV_002'})
p.activate_pending()
assert(not p.paused() and #f:records('CHOICE_APPLIED')==4)
print('PASS real seal awards, required spell, full three-choice pool, owner isolation and duplicate submission')

assert(combat.apply_upgrade(heroes[1],spell))
for seat=3,4 do assert(combat.apply_upgrade(heroes[seat],imprint)) end
-- A cast-time upgrade should first affect the next cast, like the flight's range and damage.
local snapshot_target=f:enemy(origins[4]+60,0)
local airborne=assert(combat.cast_spell(heroes[4],spell))
local last=assert(combat.preview_upgrade(heroes[4],imprint))
assert(last.before==5 and last.after==6 and combat.apply_upgrade(heroes[4],imprint))
assert(airborne.max_hits==5 and not combat.preview_upgrade(heroes[4],imprint) and not combat.apply_upgrade(heroes[4],imprint))
f:step(2)
assert(airborne.hits==1 and airborne.ended=='no_target' and snapshot_target.unit:get_hp()==9835)
combat.remove(snapshot_target,'end_snapshot')

local lanes,flights={},{}
for seat,x in ipairs(origins) do
    lanes[seat]={}
    for n=1,7 do lanes[seat][n]=f:enemy(x+n*45,0,2000) end
end
for seat,hero in ipairs(heroes) do flights[seat]=assert(combat.cast_spell(hero,spell)) end
f:step(8)
for seat,flight in ipairs(flights) do
    local cap=seat+2
    assert(flight.max_hits==cap and flight.hits==cap and flight.ended=='target_cap')
    for n,enemy in ipairs(lanes[seat]) do
        local expected=n<=cap and 165 or 0
        assert(2000-enemy.unit:get_hp()==expected and enemy.hits==(n<=cap and 1 or 0))
        if n<=cap then
            assert(flight.struck[enemy.id] and not combat.resolve(flight.key..'.t'..enemy.id,'spell',heroes[seat],enemy,165))
        end
    end
    print(('MEASURE P%d rank=%d distinct_targets=%d loss_each=165 remaining_untouched=%d'):format(seat,seat-1,cap,7-cap))
end
assert(#combat.wings.instances()==0)
for _,targets in ipairs(lanes) do
    for _,enemy in ipairs(targets) do combat.remove(enemy,'end_measure') end
end
local a,b=f:enemy(origins[4]+30,0,2000),f:enemy(origins[4]+60,0,2000)
local limited=assert(combat.cast_spell(heroes[4],spell))
f:step(12)
assert(limited.hits==2 and limited.ended=='no_target' and a.unit:get_hp()==1835 and b.unit:get_hp()==1835)
print('PASS cast snapshots keep their original cap, each target takes one hit per flight, and a cap-six flight ends after two available targets')
