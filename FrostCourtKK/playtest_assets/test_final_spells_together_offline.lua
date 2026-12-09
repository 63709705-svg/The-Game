-- Keep one die, a three-shock field, and a charging wheel live in the same combat.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=fixture(true)
local combat,hero=room.c,room:hero(1)
combat.set_autocast(false)
local draws=0
GameAPI=GameAPI or {}
GameAPI.get_random_int=function(lo,hi)
    assert(lo==1 and hi==6)
    draws=draws+1
    return 6
end
local lock=room:enemy(360,0)
local overlap=room:enemy(500,0)
local outside=room:enemy(0,850)
local spells={'SP_023','SP_024','SP_025'}
local casts={}
for _,spell in ipairs(spells) do assert(combat.apply_upgrade(hero,spell)) end
for _,spell in ipairs(spells) do casts[spell]=assert(combat.cast_spell(hero,spell)) end
combat.set_paused(true)
room:step(20)
assert(draws==0 and lock.hits==0 and overlap.hits==0)
combat.set_paused(false)
room:step(30)
assert(draws==1)
assert(lock.hits==3 and math.abs(lock.unit:get_hp()-(10000-210-48-96))<.01)
assert(overlap.hits==3 and math.abs(overlap.unit:get_hp()-(10000-210-2*48))<.01)
assert(outside.hits==0)
local unique={}
for _,spell in ipairs(spells) do
    local cast=casts[spell]
    assert(cast.ended and not unique[cast.key])
    unique[cast.key]=true
    for _,hit in ipairs(room:records('DAMAGE_APPLIED',spell)) do
        assert(hit.key:sub(1,#cast.key+1)==cast.key..'.' and not unique[hit.key])
        unique[hit.key]=true
    end
end
for _,spell in ipairs(spells) do assert(combat.cast_spell(hero,spell)) end
combat.finish_round()
room:step(30)
assert(draws==1 and lock.hits==3 and overlap.hits==3 and outside.hits==0)
assert(#combat.dice.instances()==0 and #combat.tremor.instances()==0 and #combat.buzzsaw.instances()==0)
print('PASS simultaneous die, tremors and wheel: distinct hit areas and damage receipts, one draw on landing, and cancellation.')
