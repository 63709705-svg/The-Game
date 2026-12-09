-- Replay EN_005 with the original projectile, damage accounting and scenery geometry.
local _, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local make_room = assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Spitter = require 'mifa_spitter'

local function start()
    local f, heroes, ai = make_room(false)
    ai.set_spawning(false)
    for seat, h in ipairs(heroes) do h.unit.p = point(1900, 300 * seat) end
    return f, heroes, ai, Spitter.new(f.world)
end

local function lock(f, ai, shots, x, y, target, tx, ty)
    local caster = assert(ai.spawn(x, y, {kind = 'EN_005', fixture = true}))
    target.unit.p = point(tx, ty)
    assert(Spitter.can_aim(f.world.layout, x, y, tx, ty))
    shots.think({actor = caster}, f.t, target, math.sqrt((tx-x)^2 + (ty-y)^2))
    assert(#f:records('SPIT_WARN') > 0)
    return ('r1.v%d.1'):format(caster.id)
end

local function advance(f, shots, tick)
    while f.t < tick do
        f.t = f.t + 1
        shots.step(f.t)
        f.c.step()
    end
end

local function crossing(keep_targets)
    local f, heroes, ai, shots = start()
    f.t = 1
    local key1 = lock(f, ai, shots, 260, -500, heroes[1], 740, -500)
    local key2 = lock(f, ai, shots, 500, -740, heroes[2], 500, -260)
    assert(key1 ~= key2)
    advance(f, shots, 21)
    local fired = f:records('SPIT_FIRE')
    assert(#fired == 2 and fired[1].key == key1 and fired[2].key == key2)
    if not keep_targets then
        heroes[1].unit.p, heroes[2].unit.p = point(1900,300), point(1900,600)
    end
    advance(f, shots, 30)
    local before = shots.visible_lanes()
    assert(#before == 2 and before[1].x == 476 and before[1].y == -500)
    assert(before[2].x == 500 and before[2].y == -524)
    advance(f, shots, 31)
    local same = shots.visible_lanes()
    assert(#same == 2 and same[1].x == 500 and same[1].y == -500)
    assert(same[2].x == same[1].x and same[2].y == same[1].y)
    advance(f, shots, 32)
    local after = shots.visible_lanes()
    assert(#after == 2 and after[1].x == 524 and after[1].y == -500)
    assert(after[2].x == 500 and after[2].y == -476 and #f:records('SPIT_END') == 0)
    advance(f, shots, 77)
    local ended = f:records('SPIT_END')
    assert(#ended == 2 and ended[1].key == key1 and ended[2].key == key2)
    local reason = keep_targets and 'hit' or 'timeout'
    local end_tick = keep_targets and 39 or 77
    for _, e in ipairs(ended) do assert(e.reason == reason and e.tick == end_tick) end
    local damage = f:records('DAMAGE_APPLIED')
    if keep_targets then
        assert(ended[1].hit == '1' and ended[2].hit == '2')
        assert(#damage == 2 and damage[1].key == key1 and damage[2].key == key2)
    else assert(#damage == 0) end
    local hp = keep_targets and 92 or 100
    assert(heroes[1].unit:get_hp() == hp and heroes[2].unit:get_hp() == hp)
    print(('CROSS target=%s keys=%s,%s fire=21 before30=(476,-500)/(500,-524) coincident31=(500,-500) live31=%d after32=(524,-500)/(500,-476) live32=%d end=%s/%s tick=%d damage_events=%d hp=%d/%d')
        :format(keep_targets and 'stay' or 'leave',key1,key2,#same,#after,ended[1].reason,ended[2].reason,end_tick,#damage,hp,hp))
end

crossing(true)
crossing(false)

local f, heroes, ai, shots = start()
f.t = 1
-- Lock before the test rock. After launch, the player moves behind the same rock.
local key = lock(f, ai, shots, 0, 0, heroes[1], 0, 100)
advance(f, shots, 21)
heroes[1].unit.p = point(0,500)
advance(f, shots, 77)
local ended = assert(f:records('SPIT_END')[1])
assert(#f:records('SPIT_END') == 1 and ended.key == key and ended.reason == 'rock')
assert(ended.tick == 28 and tonumber(ended.x) == 0 and tonumber(ended.y) == 163)
assert(#f:records('DAMAGE_APPLIED') == 0 and heroes[1].unit:get_hp() == 100)
print(('ROCK key=%s fire=21 end=%s at=(%s,%s) tick=%d damage_events=0 hp=100'):format(key,ended.reason,ended.x,ended.y,ended.tick))
