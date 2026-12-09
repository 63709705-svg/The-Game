-- The original target and the owner may disappear in different parts of one pulse.
local fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function scene(spell)
    local f = fixture(true)
    f.c.set_autocast(false)
    local owner = f:hero(1)
    assert(f.c.apply_upgrade(owner, spell))
    return f, owner
end

for _,spell in ipairs({'SP_007', 'SP_013'}) do
    for _,entry in ipairs({'area', 'combat'}) do
        local f, owner = scene(spell)
        local x = spell == 'SP_007' and -160 or 350
        local first, rear = f:enemy(x, 0, 1), f:enemy(x, 0)
        local zone = assert(f.c.cast_spell(owner, spell, first))
        f.world.on_enemy_death = function(actor)
            assert(actor == first)
            if entry == 'area' then f.c.area.step() else f.c.step() end
        end
        f:step(spell == 'SP_007' and 1 or 10)
        assert(zone.pulse == 1 and rear.hits == 1, ('%s %s pulses=%d rear_hits=%d'):format(spell, entry, zone.pulse, rear.hits))
        f:step(40)
        local expected = spell == 'SP_007' and 1 or 3
        assert(zone.pulse == expected and rear.hits == expected and rear.unit:get_hp() == 10000 - expected * zone.damage)
        assert(#f:records('AREA_END', spell) == 1)
        print(('GROUND %s replay_at_death=%s first_tick_pulses=1 total_pulses=%d rear_hp=%g'):format(spell, entry, expected, rear.unit:get_hp()))
    end
end

do
    local f = fixture(true)
    f.c.set_autocast(false)
    local owner, enemy = f:hero(1), f:enemy(750, 0)
    local shot = assert(f.c.cast(owner, enemy))
    f:step(1)
    local x = shot.x
    f.c.step()
    assert(shot.x == x, ('battle tick replay advanced projectile twice: %g -> %g'):format(x, shot.x))
    f:step(1)
    assert(shot.x > x)
    print(('CLOCK tick1_x=%g retry_x=%g tick2_x=%g'):format(x, x, shot.x))
end

do
    local spell = 'SP_013'
    local f, owner = scene(spell)
    local left, right = f:enemy(-550, 0, 1), f:enemy(550, 0)
    local nearby = f:enemy(-570, 0)
    local zone = assert(f.c.cast_spell(owner, spell))
    assert(zone.x == -550 and zone.y == 0)
    assert(f.c.resolve('fixture.original', 'spell', owner, left, 10))
    f:step(10)
    assert(nearby.hits == 1 and right.hits == 0)
    local before = nearby.unit:get_hp()
    local accepted, why = f.c.area_hit(zone, 1, nearby, zone.damage)
    assert(not accepted and why == 'duplicate' and nearby.unit:get_hp() == before)
    -- A target entering after this pulse is first eligible on the next real pulse.
    right.unit.p = point(zone.x, zone.y)
    accepted, why = f.c.area_hit(zone, 1, right, zone.damage)
    assert(not accepted and why == 'closed_area' and right.hits == 0 and right.unit:get_hp() == 10000)
    right.unit.p = point(550, 0)
    -- Losing the hero's life preserves a committed vortex; leaving the seat ends it.
    assert(f.c.set_ghost(owner, true))
    f:step(10)
    assert(nearby.hits == 2)
    assert(f.c.leave_seat(1, 'native_leave'))
    f:step(30)
    local ends = f:records('AREA_END', spell)
    assert(#ends == 1 and ends[1].reason == 'left' and ends[1].hits == '2')
    assert(nearby.hits == 2 and right.hits == 0 and #f.c.area.instances() == 0)
    print(('GROUND %s lock=%d anchor=%.0f,%.0f hits=%d,%d duplicate_hp=%g end=%s')
        :format(spell, left.id, zone.x, zone.y, nearby.hits, right.hits, before, ends[1].reason))
end

for _,spell in ipairs({'SP_007', 'SP_013'}) do
    for _,reason in ipairs({'left', 'round_ended'}) do
        local f, owner = scene(spell)
        local x = spell == 'SP_007' and -160 or 350
        local first, rear = f:enemy(x, 0, 1), f:enemy(x, 0)
        local zone = assert(f.c.cast_spell(owner, spell, first))
        f.world.on_enemy_death = function(actor)
            assert(actor == first)
            if reason == 'left' then assert(f.c.leave_seat(1, 'native_leave'))
            else f.c.finish_round() end
        end
        f:step(45)
        local ends = f:records('AREA_END', spell)
        assert(#ends == 1 and ends[1].reason == reason and ends[1].hits == '1',
            ('%s expected end=%s hits=1; observed end=%s hits=%s'):format(
                spell, reason, ends[1] and ends[1].reason or 'missing', ends[1] and ends[1].hits or 'missing'))
        assert(first.hits == 1 and first.unit:get_hp() == 0 and rear.hits == 0 and rear.unit:get_hp() == 10000)
        assert(zone.ended == reason and #f.c.area.instances() == 0 and f.c.area.fx_count() == 0)
        local damage = f:records('DAMAGE_APPLIED', spell)
        assert(#damage == 1 and damage[1].target == tostring(first.id))
        print(('GROUND %s callback=%s targets=%d,%d hp=0,%d damage_records=%d end_hits=%s')
            :format(spell, reason, first.id, rear.id, rear.unit:get_hp(), #damage, ends[1].hits))
    end
end
