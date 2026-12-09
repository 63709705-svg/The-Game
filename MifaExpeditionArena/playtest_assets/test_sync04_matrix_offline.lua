-- One real cast per independent room. A and B occupy exactly the same eligible point.
local fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local config = require 'mifa_build_config'
local hp = 10000

-- `now` is the cast-tick damage. `later` is the expected order per subsequent phase.
-- Killing A removes it from area/sweep contacts; a fresh nearest search can pick B.
-- Locked homing casts end when their original actor dies.
local rules = {
    {x=180, now='A', later='', lock='BEAM_LOCK', finish='round_ended', lost_end='target_dead'}, -- 001
    {x=120, now='AB', later='AB', finish='completed'},                                    -- 002
    {x=240, later='A', lock='CAST_COMMITTED', lost='', after_leave='A', finish='hit', lost_end='target_dead'}, -- 003
    {x=240, later='AB', lock='WINGS_LOCK', finish='no_target'},                            -- 004
    {x=160, later='AB', finish='owner_contact'},                                           -- 005
    {x=240, later='A', lost='B', after_leave='A', finish='hit,range,range,range'},         -- 006, east rune
    {x=-160, later='AB', finish='contact'},                                                -- 007, rear mark
    {x=240, later='AB', lock='FALLING_START', finish='landed'},                            -- 008
    {x=-360, later='AB', finish='completed'},                                              -- 009, rear blast
    {x=160, later='A', lost='B', phases=4, finish='expired'},                             -- 010, pet chooses per strike
    {x=240, later='AB', lock='CAST_COMMITTED', finish='range'},                            -- 011
    {x=240, later='AB', phases=2, lock='RETURNBLADE_START', finish='returned'},           -- 012, outward/return
    {x=240, later='AB', phases=3, lock='AREA_CAST', finish='expired'},                     -- 013
    {x=240, later='A', lost='B', finish='range'},                                          -- 014, middle blade, one target cap
    {x=60, later='AB', phases=8, finish='expired'},                                       -- 015, six-tick road pulse
    {x=60, later='AB', phases=30, finish='expired'},                                      -- 016, 120 cm post span
    {x=240, later='AB', lock='SLAM_START', finish='closed'},                               -- 017
    {x=140, now='AB', later='', finish='expired'},                                        -- 018
    {x=130, later='AB', lock='BARRAGE_START', finish='expired'},                           -- 019, first row center
    {x=250, now='AB', later='AB', phases=3, finish='expired'},                            -- 020, three turns
    {x=130, later='AB', finish='completed'},                                              -- 021, sweep across front
    {x=160, later='A', lost='B', phases=6, finish='expired'},                             -- 022, sentry chooses per strike
    {x=360, later='AB', finish='completed'},                                              -- 023, die lands forward
    {x=240, later='AB', lock='TREMOR_START', finish='completed'},                         -- 024, first impact site
    {x=240, later='AB', lock='BUZZ_START', lost='', finish='arrived', lost_end='target_lost'}, -- 025
}

local function move(number, owner, tick)
    if number == 5 and tick == 1 then
        owner.unit.p = point(160, 0)
    elseif number == 15 and tick <= 4 then
        owner.unit.p = point(20 * tick, 0)
    elseif number == 16 and tick <= 12 then
        owner.unit.p = point(10 * tick, 0)
    end
end

local function shot_end(shot)
    return shot.cancel_reason or (shot.resolved and 'hit')
end

local function final_reason(number, cast)
    if number == 6 then
        local reasons = {}
        assert(#cast == 4)
        for i, shot in ipairs(cast) do reasons[i] = assert(shot_end(shot)) end
        return table.concat(reasons, ',')
    elseif number == 3 or number == 11 then
        return shot_end(cast)
    end
    return cast.ended
end

local function run(number, rule, scenario)
    local spell = ('SP_%03d'):format(number)
    local f = fixture(true, 8000)
    local combat, owner, peer = f.c, f:hero(1), f:hero(2, 1800, 1300)
    combat.set_autocast(false)
    if number ~= 3 then assert(combat.apply_upgrade(owner, spell)) end
    local a, b = f:enemy(rule.x, 0, hp), f:enemy(rule.x, 0, hp)
    local by_id = {[a.id]=a, [b.id]=b}
    assert(a.id < b.id)
    local order, keys, seen, ledger = {}, {}, {}, {[a]=hp, [b]=hp}
    local cursor, rolls = 1, 0
    local stats = combat.spell_stats(owner, spell)
    local damage = number == 23 and stats.damage * 1.1 or stats.damage -- fixed face four
    local function check(value, detail)
        assert(value, ('%s %s tick=%d %s'):format(spell, scenario, f.t, detail))
    end
    local function near(left, right) return math.abs(left - right) < .011 end

    -- Observe each committed receipt and immediately redeliver its key to the real resolver.
    -- Read HP after every real step as well as after the replay (including multi-hit steps).
    local function collect()
        for i=cursor,#f.events do
            local row = f.events[i]
            if row.event == 'DAMAGE_APPLIED' and row.spell == spell then
                local actor = assert(by_id[tonumber(row.target)], 'unexpected damage recipient')
                check(not seen[row.key], 'duplicate damage key '..row.key)
                check(tonumber(row.source)==owner.id and near(tonumber(row.before), ledger[actor]), 'broken HP ledger '..row.key)
                ledger[actor] = ledger[actor] - damage
                check(near(tonumber(row.actual), ledger[actor]) and near(tonumber(row.amount), damage), 'wrong native damage '..row.key)
                seen[row.key] = true
                order[#order+1] = actor == a and 'A' or 'B'
                keys[#keys+1] = ('%s@%d'):format(row.key, f.t)
                local before = actor.unit:get_hp()
                local applied = combat.resolve(row.key, 'spell', owner, actor, damage)
                check(not applied and actor.unit:get_hp()==before, 'replay changed HP '..row.key)
            end
        end
        cursor = #f.events + 1
        check(near(a.unit:get_hp(), ledger[a]) and near(b.unit:get_hp(), ledger[b]), 'HP differs from receipts')
    end
    GameAPI = GameAPI or {}
    local previous_random = GameAPI.get_random_int
    GameAPI.get_random_int = function(lo, hi)
        check(number==23 and lo==1 and hi==6, 'unexpected synchronized random draw')
        rolls = rolls + 1
        return 4
    end
    local cast = assert(combat.cast_spell(owner, spell), 'failed cast '..spell)
    local lock_id = '-'
    if rule.lock then
        local first = assert(f:records(rule.lock, spell)[1], 'missing original lock '..spell)
        check(tonumber(first.target)==a.id, 'equal-distance lock '..tostring(first.target))
        lock_id = first.target
    end
    collect()
    local now = rule.now or ''
    check(table.concat(order)==now, 'cast-tick order '..table.concat(order)..' expected '..now)

    local later, finish = rule.later, rule.finish
    if scenario == 'first_dead' then
        check(combat.resolve('fixture.matrix.finisher', 'spell', peer, a, hp), 'second seat finisher rejected')
        check(a.deaths==1 and a.last_source==peer.id and a.unit:get_hp()==0, 'second seat death not committed')
        ledger[a] = 0
        later = rule.lost or later:gsub('A', '')
        finish = rule.lost_end or finish
    elseif scenario == 'owner_left' then
        check(combat.leave_seat(1, 'native_leave') and combat.has_left(1), 'owner still present')
        check(not combat.cast_spell(owner, spell), 'departed caster issued another cast')
        later = rule.after_leave or ''
        finish = rule.after_leave and finish or 'left'
    end
    local phases = rule.phases or 1
    local expected = now .. later:rep(phases)
    local limit = number == 16 and 225 or 105
    for tick=1,limit do
        if scenario ~= 'owner_left' then move(number, owner, tick) end
        f:step(1)
        collect()
    end
    local observed = table.concat(order)
    check(observed==expected, 'target order '..observed..' expected '..expected)
    if scenario == 'equal' then check(#order>0, 'geometry produced no damage') end
    if number == 16 and scenario ~= 'owner_left' then
        check(#cast.posts==2 and cast.distance==120 and cast.pulses==30, 'post span/pulse count')
    elseif number == 15 and scenario ~= 'owner_left' then
        check(#cast.segments==4 and cast.length==80, 'road never traced real steps')
    elseif number == 5 and scenario ~= 'owner_left' then
        local pulse = f:records('AREA_PULSE', spell)[1]
        check(pulse and pulse.reason=='owner_contact' and tonumber(pulse.activator)==owner.id, 'owner did not step on mark')
    end
    if number == 1 and scenario=='equal' then
        check(combat.beam.current(owner)==cast, 'beam lost live lock before round end')
        combat.finish_round()
    end
    local reason = final_reason(number, cast)
    check(reason==finish, 'termination '..tostring(reason)..' expected '..finish)
    check(#combat.projectiles()==0 and combat.pending_bursts()==0, 'orphaned projectile or burst')
    check(rolls == (number==23 and scenario~='owner_left' and 1 or 0), 'wrong number of dice draws')
    GameAPI.get_random_int = previous_random
    print(('SYNC04_MATRIX spell=%s scenario=%s point=%d,0 A=%d B=%d lock=%s cast_hits=%d hits=%s hp=%g,%g end=%s replays=%d keys=%s')
        :format(spell, scenario, rule.x, a.id, b.id, lock_id, #now, observed=='' and '-' or observed,
            a.unit:get_hp(), b.unit:get_hp(), reason, #keys, #keys==0 and '-' or table.concat(keys, ',')))
end

assert(#rules==25 and #config.spell_order==#rules)
for number, rule in ipairs(rules) do
    assert(config.spells[('SP_%03d'):format(number)])
    for _, scenario in ipairs({'equal', 'first_dead', 'owner_left'}) do run(number, rule, scenario) end
end
print('SYNC04_MATRIX PASS spells=25 scenarios=3 rooms=75')
