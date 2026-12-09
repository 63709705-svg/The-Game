-- The native tests use the same enemy controller and blocker geometry.
local _, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room = assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local f, heroes, ai, _, step = room(false)
ai.set_spawning(false)
for _, hero in ipairs(heroes) do hero.unit.p = point(1400, 0) end
local flower = assert(ai.spawn(0, 0, {kind='EN_012', fixture=true}))
heroes[1].unit.p = point(-760, 0)
heroes[2].unit.p = point(760, 0)
step(5)
local first = assert(f:records('SPIT_WARN')[1])
assert(first.source == tostring(flower.id) and first.target == '1')
local scheduled = tonumber(first.fire_at)
step(scheduled - 1)
-- Target still within range but the rock at (0,250) now blocks the launch line.
heroes[1].unit.p = point(0, 500)
step(scheduled)
assert(#f:records('SPIT_FIRE') == 0)
local cancel = assert(f:records('SPIT_WARN_CANCEL')[1])
assert(cancel.key == first.key and cancel.reason == 'out_of_sight')

-- Both the old and the alternative candidate stay hidden for two full cooldowns.
heroes[2].unit.p = point(0, 600)
step(scheduled + 150)
assert(#f:records('SPIT_WARN') == 1 and #f:records('SPIT_FIRE') == 0)
heroes[2].unit.p = point(760, 0)
while #f:records('SPIT_WARN') < 2 and f.t < scheduled + 215 do step(f.t + 1) end
local second = assert(f:records('SPIT_WARN')[2])
assert(second.key ~= first.key and second.target == '2')
local last = tonumber(second.fire_at)
step(last)
assert(#f:records('SPIT_FIRE') == 1 and f:records('SPIT_FIRE')[1].key == second.key)
step(last + 65)
assert(heroes[2].unit:get_hp() == 92 and heroes[1].unit:get_hp() == 100)
assert(heroes[3].unit:get_hp() == 100 and heroes[4].unit:get_hp() == 100)
assert(flower.unit.orders == 0 and flower.unit.p:get_x() == 0 and flower.unit.p:get_y() == 0)
print(('FLOWER scheduled=%d cancel=%s hidden_until=%d retarget=P2 fire=%d hit=8 movement_orders=0'):format(
    scheduled, cancel.reason, scheduled + 150, last))
