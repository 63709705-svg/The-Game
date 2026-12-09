-- Focused offline validation exercises the same build, area resolver, scheduler and removal paths.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local spell='SP_018'
local cadence=fixture(true)
local holder=cadence:hero(1)
assert(cadence.c.apply_upgrade(holder,spell))
local stats=cadence.c.spell_stats(holder,spell)
assert(stats.damage==51 and stats.radius==223 and stats.frequency==1.8)
cadence.c.set_autocast(true)
cadence:step(100)
cadence.c.set_paused(true)
for _=1,14 do cadence.c.step() end
assert(#cadence:records('AREA_CAST',spell)==9)
cadence.c.set_paused(false)
cadence:step(100)
local pulse=cadence:records('AREA_PULSE',spell)
assert(#pulse==18)
for i,r in ipairs(pulse) do assert(r.tick==math.ceil(i*20/1.8) and r.reason=='self' and r.pulse=='1') end
print('PASS 20 Hz scheduler: no target, 18 pulses over 200 active ticks; 12, 23, 34 ... 100 ... 200; 14 paused callbacks produce no pulses.')

local shared=fixture(true)
local a,b=shared:hero(1,0,0),shared:hero(2,400,0)
local target=shared:enemy(200,0,1000)
for _,owner in ipairs({a,b}) do assert(shared.c.apply_upgrade(owner,spell)) end
local first=assert(shared.c.cast_spell(a,spell))
local second=assert(shared.c.cast_spell(b,spell))
local hits=shared:records('DAMAGE_APPLIED',spell)
assert(first.id~=second.id and #hits==2 and hits[1].tick==hits[2].tick and hits[1].key~=hits[2].key)
assert(hits[1].source=='1' and hits[2].source=='2' and target.hits==2 and target.unit:get_hp()==898)
print('PASS two owners at the same tick: separate area and hit IDs, 51 each on a shared target (1000 to 898).')

local ender=fixture(true)
local source=ender:hero(1)
local killing=ender:enemy(30,0,10)
local spared=ender:enemy(45,0,800)
assert(ender.c.apply_upgrade(source,spell))
ender.world.on_enemy_death=function(actor)
    assert(actor==killing)
    ender.c.finish_round()
end
assert(ender.c.cast_spell(source,spell))
local final=ender:records('DAMAGE_APPLIED',spell)
assert(#final==1 and final[1].target==tostring(killing.id) and spared.hits==0)
assert(#ender.c.area_instances()==0 and ender.c.area_fx_count()==0)
print('PASS first target ends the round during a pulse: later target receives no damage and area/effects are cleared.')

assert(loadfile('playtest_assets/test_piercing_room_offline.lua'))('lampfield')

