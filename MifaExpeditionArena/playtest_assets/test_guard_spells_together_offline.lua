-- A single four-slot hero casts all three guard spells on the same simulation tick.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=fixture(true)
local combat,hero=room.c,room:hero(1)
combat.set_autocast(false)
local near=room:enemy(180,0)
local rim=room:enemy(250,0)
local outside=room:enemy(800,0)
local spells={'SP_020','SP_021','SP_022'}
for _,spell in ipairs(spells) do assert(combat.apply_upgrade(hero,spell)) end
local casts={}
for _,spell in ipairs(spells) do casts[spell]=assert(combat.cast_spell(hero,spell)) end

assert(rim.hits==1 and near.hits==0)
combat.set_paused(true)
room:step(40)
for _,cast in pairs(casts) do assert(cast.age==0) end
combat.set_paused(false)
room:step(16)
assert(near.hits==2 and near.unit:get_hp()==10000-138-119)
assert(rim.hits==1 and rim.unit:get_hp()==10000-140)
near.unit.p=point(750,0)
room:step(14)
assert(near.hits==2 and rim.hits==3 and rim.unit:get_hp()==10000-2*140-119)
assert(outside.hits==0 and casts.SP_021.ended and not casts.SP_020.ended and not casts.SP_022.ended)

local seen={}
for _,spell in ipairs(spells) do
    local key=casts[spell].key
    assert(not seen[key])
    seen[key]=true
    for _,hit in ipairs(room:records('DAMAGE_APPLIED',spell)) do
        assert(hit.key:sub(1,#key+1)==key..'.' and not seen[hit.key])
        seen[hit.key]=true
    end
end
combat.finish_round()
room:step(110)
assert(rim.hits==3 and near.hits==2 and outside.hits==0)
assert(#combat.scythe.instances()==0 and #combat.swipe.instances()==0 and #combat.vine.instances()==0)
print('PASS guard spells on one hero: separate timing, geometry, retargeting, damage receipts, pause and cleanup.')
