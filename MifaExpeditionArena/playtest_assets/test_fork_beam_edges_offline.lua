-- Exercise the shipped build, beam clock, targeting and damage pipeline together.
local fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local spell, fork, seek = 'SP_001', 'AU_002', 'AU_003'

local function near(actual, expected)
    assert(math.abs(actual - expected) < 1e-6, ('expected %.8f, got %.8f'):format(expected, actual))
end

local function learn(room, hero, card)
    assert(room.c.apply_upgrade(hero, card), 'cannot learn ' .. card)
end

local function room_with_beams(rank)
    local room = fixture(true)
    local caster = room:hero(1)
    room.c.set_autocast(false)
    learn(room, caster, spell)
    for _ = 1, rank do learn(room, caster, fork) end
    return room, caster
end

local trial = fixture(false)
assert(not trial.c.preview_upgrade(trial:hero(1), fork))
local untrained = fixture(true)
assert(not untrained.c.preview_upgrade(untrained:hero(1), fork))
for rank = 0, 6 do
    local room, caster = room_with_beams(rank)
    local targets = {}
    for i = 1, 8 do targets[i] = room:enemy(i * 40, 0, 4000) end
    local count = 1 + rank
    local total = 104 * (1 + .2 * rank)
    local share = total / count
    assert(room.c.cast_spell(caster, spell))
    assert(not room.c.cast_spell(caster, spell)) -- same tick, same clock
    local applied = 0
    for i, target in ipairs(targets) do
        assert(target.hits == (i <= count and 1 or 0))
        local loss = 4000 - target.unit:get_hp()
        near(loss, i <= count and share or 0)
        applied = applied + loss
        if i <= count then assert(room.c.beam.current(caster, i).target == target) end
    end
    near(applied, total)
    local keys = {}
    for _, rec in ipairs(room:records('DAMAGE_APPLIED', spell)) do
        assert(not keys[rec.key]); keys[rec.key] = true
    end
    assert(#room:records('DAMAGE_APPLIED', spell) == count)
    if rank == 6 then
        assert(not room.c.preview_upgrade(caster, fork) and not room.c.apply_upgrade(caster, fork))
    end
    print(('PASS rank %d: %d distinct targets, %.6f each, %.6f combined'):format(rank, count, share, applied))
    room.c.finish_round()
    for slot = 1, count do assert(not room.c.beam.current(caster, slot)) end
end

-- Real HP and a live change to range distinguish empty branches from extra damage.
local scarce, owner = room_with_beams(6)
local one = scarce:enemy(100, 0, 5000)
assert(scarce.c.cast_spell(owner, spell))
local held = scarce.c.beam.current(owner, 1)
assert(held.target == one and not scarce.c.beam.current(owner, 2))
local single_share = 104 * 2.2 / 7
near(5000 - one.unit:get_hp(), single_share)
local other = scarce:enemy(120, 0, 5000)
scarce:step(11)
assert(scarce.c.cast_spell(owner, spell))
local branch = scarce.c.beam.current(owner, 2)
assert(branch.target == other and scarce.c.beam.current(owner, 1) == held)
one.unit.p = point(751, 0)
scarce:step(1)
assert(held.ended and not scarce.c.beam.current(owner, 1) and scarce.c.beam.current(owner, 2) == branch)
scarce:step(10)
scarce.c.cast_spell(owner, spell)
near(5000 - one.unit:get_hp(), 2 * single_share)
near(5000 - other.unit:get_hp(), 2 * single_share)
assert(other.hits == 2)
one.unit.p = point(750, 0)
scarce:step(11)
scarce.c.cast_spell(owner, spell)
local replacement = scarce.c.beam.current(owner, 1)
assert(replacement ~= held and replacement.target == one and scarce.c.beam.current(owner, 2) == branch)
assert(one.hits == 3 and other.hits == 3)
print('PASS rank six with 1-2 targets: empty slots stay empty, surviving slot and cadence persist, returning to 750 cm creates a new lock')

local paused, upgrading = room_with_beams(0)
local original = paused:enemy(80, 0, 1500)
local added = paused:enemy(120, 0, 1500)
local before = assert(paused.c.cast_spell(upgrading, spell))
paused.c.set_paused(true)
learn(paused, upgrading, fork)
assert(not paused.c.cast_spell(upgrading, spell))
assert(not paused.c.beam.current(upgrading, 2) and added.hits == 0)
paused.c.set_paused(false)
paused:step(10)
assert(not paused.c.cast_spell(upgrading, spell))
paused:step(1)
assert(paused.c.cast_spell(upgrading, spell) == before)
assert(paused.c.beam.current(upgrading, 2).target == added)
near(original.unit:get_hp(), 1500 - 104 - 62.4)
near(added.unit:get_hp(), 1500 - 62.4)
print('PASS taking the imprint during a held lock: no free pulse or clock reset, next due tick applies two equal shares')

local mixed, seeker = room_with_beams(1)
learn(mixed, seeker, seek)
for _ = 1, 4 do learn(mixed, seeker, 'UG_006') end
local lower = mixed:enemy(50, 0, 5000)
lower.unit:set_hp(800)
local older = mixed:enemy(750, 0, 2400)
local newer = mixed:enemy(200, 0, 2400)
local highest = mixed:enemy(300, 0, 2450)
mixed.c.cast_spell(seeker, spell)
assert(mixed.c.beam.current(seeker, 1).target == highest and mixed.c.beam.current(seeker, 2).target == older)
near(highest.unit:get_hp(), 2450 - 109.2)
near(older.unit:get_hp(), 2400 - 109.2)
assert(lower.hits == 0 and newer.hits == 0)
print('PASS fork + seeking + four power ranks: highest current HP and stable tie ID, two HP deltas of 109.2')

-- Each owner's pulse and occupied targets are independent even on the same enemies.
local pair, first = room_with_beams(1)
local second = pair:hero(2)
learn(pair, second, spell)
local shared = pair:enemy(100, 0, 2000)
local companion = pair:enemy(200, 0, 2000)
pair.c.cast_spell(first, spell)
pair.c.cast_spell(second, spell)
near(shared.unit:get_hp(), 2000 - 62.4 - 104)
near(companion.unit:get_hp(), 2000 - 62.4)
local keep = pair.c.beam.current(first, 2)
pair.c.set_paused(true)
for _ = 1, 12 do pair.c.step() end
assert(not pair.c.cast_spell(first, spell) and not pair.c.cast_spell(second, spell))
pair.c.set_paused(false)
pair.c.leave_seat(second.id, 'test_departure')
pair:step(11)
pair.c.cast_spell(first, spell)
assert(keep == pair.c.beam.current(first, 2) and not pair.c.beam.current(second))
near(shared.unit:get_hp(), 2000 - 2 * 62.4 - 104)
near(companion.unit:get_hp(), 2000 - 2 * 62.4)
print('PASS overlapping owners: shared target takes 62.4 and 104 independently; pause adds no hit and peer departure preserves both owner locks')

local fighting, fighter = room_with_beams(1)
local weak = fighting:enemy(100, 0, 100)
local strong = fighting:enemy(150, 0, 2000)
local waiting = fighting:enemy(200, 0, 2000)
fighting.c.cast_spell(fighter, spell)
local old = fighting.c.beam.current(fighter, 1)
local continuing = fighting.c.beam.current(fighter, 2)
fighting:step(11)
fighting.c.cast_spell(fighter, spell)
assert(weak.deaths == 1 and old.ended == 'target_dead' and not fighting.c.beam.current(fighter, 1))
assert(fighting.c.beam.current(fighter, 2) == continuing and strong.hits == 2 and waiting.hits == 0)
fighting:step(11)
fighting.c.cast_spell(fighter, spell)
assert(fighting.c.beam.current(fighter, 1).target == waiting and fighting.c.beam.current(fighter, 2) == continuing)
assert(weak.hits == 2 and strong.hits == 3 and waiting.hits == 1)
print('PASS individual lethal hit: one death, no same-tick replacement hit, surviving branch fires on time, vacant branch refills on next pulse')

-- A lethal first branch can synchronously settle the encounter before the second hits.
local finish, attacker = room_with_beams(1)
local dying = finish:enemy(100, 0, 5)
local spare = finish:enemy(150, 0, 500)
local deaths = 0
finish.world.on_enemy_death = function(actor)
    assert(actor == dying)
    deaths = deaths + 1
    finish.c.finish_round()
end
finish.c.cast_spell(attacker, spell)
finish:step(22)
assert(deaths == 1 and dying.deaths == 1 and spare.hits == 0)
assert(#finish:records('DAMAGE_APPLIED', spell) == 1 and #finish:records('BEAM_PULSE', spell) == 1)
for slot = 1, 2 do assert(not finish.c.beam.current(attacker, slot)) end
print('PASS synchronous finish on first lethal hit: one death, one pulse, zero damage to the other enemy, all locks removed')
