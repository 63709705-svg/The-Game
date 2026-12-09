local _, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local make_room = assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Spitter = require 'mifa_spitter'

local f, heroes, ai, _, advance = make_room(false)
ai.set_spawning(false)
for _, target in ipairs(heroes) do target.unit.p = point(0, 500) end
for i = 2, 4 do assert(f.c.set_ghost(heroes[i], true)) end
local source = assert(ai.spawn(0, 0, {kind = 'EN_005', fixture = true}))
-- The fixture records navigation orders while holding the shooter and the rock in place.
local function check_quiet()
    local warnings, shots = ai.ranged_counts()
    assert(warnings == 0 and shots == 0 and #ai.visible_lanes() == 0)
    assert(#f:records('SPIT_WARN') == 0 and #f:records('SPIT_FIRE') == 0)
    assert(#f:records('DAMAGE_APPLIED') == 0)
end

assert(not Spitter.can_aim(f.world.layout, 0, 0, 0, 500))
advance(600)
check_quiet()
assert(ai.target(source) == heroes[1] and source.unit.orders > 0)
print(('ticks=1..600 target=P1 rock=(0,250),r75 target=(0,500) chase_orders=%d warnings=0 shots=0 damage=0'):format(source.unit.orders))

assert(f.c.set_ghost(heroes[1], true))
advance(800)
check_quiet()
assert(not ai.target(source))
print('ticks=601..800 all_ghosts=4 target=none warnings=0 shots=0 damage=0')

heroes[2].unit.p = point(0, -480)
assert(f.c.set_ghost(heroes[2], false))
assert(Spitter.can_aim(f.world.layout, 0, 0, 0, -480))
advance(920)
local warns, fires = f:records('SPIT_WARN'), f:records('SPIT_FIRE')
local ends, damage = f:records('SPIT_END'), f:records('DAMAGE_APPLIED')
assert(ai.target(source) == heroes[2] and #warns == 2 and #fires == 2 and #ends == 2 and #damage == 2)
for i = 1, 2 do
    assert(warns[i].target == '2' and fires[i].tick == warns[i].tick + 20)
    assert(ends[i].reason == 'hit' and ends[i].hit == '2' and ends[i].key == warns[i].key)
    assert(damage[i].key == warns[i].key and fires[i].key == warns[i].key)
end
assert(warns[2].tick == fires[1].tick + 45 and warns[1].key ~= warns[2].key)
assert(heroes[2].unit:get_hp() == 84 and heroes[1].unit:get_hp() == 100)
print(('restored=P2 warns=%d/%d fires=%d/%d hit_ticks=%d/%d unique_keys=%s/%s HP_P1=100 HP_P2=84')
    :format(warns[1].tick, warns[2].tick, fires[1].tick, fires[2].tick, ends[1].tick, ends[2].tick, warns[1].key, warns[2].key))
