local fixture = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression = require 'mifa_progression'
local Build = require 'mifa_spell_build'

local function pick(game, seat, state, option)
    return game.submit(seat, state.round, state.batch_id, state.reward_id,
        option or state.choices[1].id, 'ui', state.revision)
end

local function collide(event, reverse, priority, expected)
    local field = fixture(false)
    local heroes = { field:hero(1), field:hero(2, -1400, 0) }
    local game = Progression.new(field.world, field.c, {
        reward_order = priority,
        card_roll = function() return 0 end,
        relic_pool = { 'RL_004', 'RL_005', 'RL_014' },
    })
    while Build.spell_level(heroes[2].build, 'SP_003') < 6 do
        assert(Build.apply(heroes[2].build, 'SP_003'))
    end
    for id = 1, 5 do
        assert(game.on_enemy_death({
            id = 200 + id, kind = 'EN_005', team = 'enemy',
            round = field.r, life = 1, death_recorded = true,
        }, 0, 0))
    end
    field.t = 2
    game.step(true)
    while game.orbs()[1].flight_remaining > 1 do
        field.t = field.t + 1
        game.step(true)
    end
    field.t = field.t + 1
    local tick = field.t
    local objective = { round = field.r, tick = tick, event = event }
    local chest = { round = field.r, tick = tick, id = 'field', opener = 1 }
    if reverse then
        assert(game.on_chest_open(chest))
        assert(game.on_event_success(objective))
    else
        assert(game.on_event_success(objective))
        assert(game.on_chest_open(chest))
    end
    assert(not game.on_event_success(objective))
    local accepted, reason = game.on_chest_open(chest)
    assert(not accepted and reason == 'duplicate_chest')
    game.step(true)
    assert(game.state().level == 3)
    game.activate_pending()
    local groups, ids, granted = {}, {}, { {}, {} }
    while game.paused() do
        local p1, p2 = game.choice_state(1), game.choice_state(2)
        local group = p2.reward_id and p2 or p1
        assert(not ids[group.batch_id], group.batch_id)
        ids[group.batch_id] = true
        groups[#groups+1] = group.kind == 'level' and ('level' .. group.level) or group.kind
        for seat, state in ipairs({p1, p2}) do
            if state.reward_id then
                assert(not granted[seat][state.reward_id])
                granted[seat][state.reward_id] = true
                local card
                if state.kind == 'level' then
                    if state.level == 2 then card = 'UG_006'
                    else card = seat == 1 and 'SP_007' or 'SP_003' end
                end
                assert(pick(game, seat, state, card))
                if seat == 1 and state.kind == 'level' and state.level == 3 then
                    local child = game.choice_state(1)
                    assert(child.kind == 'spell_upgrade' and child.batch_id == state.batch_id)
                    assert(child.reward_id == state.reward_id .. '.special')
                    assert(game.choice_state(2).reward_id == p2.reward_id)
                    assert(pick(game, 1, child))
                    granted[1][child.reward_id] = true
                end
            end
        end
    end
    local sequence = table.concat(groups, ',')
    assert(sequence == expected, sequence)
    for seat = 1, 2 do
        local count = 0
        for _ in pairs(granted[seat]) do count = count + 1 end
        assert(count == 5)
    end
    assert(field.t == tick and #game.queue(1) == 0 and #game.queue(2) == 0)
    assert(#field:records('CHOICE_APPLIED') == 10)
    assert(#field:records('RELIC_ACQUIRED') == 2 and #field:records('ATTUNE_APPLIED') == 1)
    assert(#field:records('SPELL_UPGRADE_QUEUED') == 1 and Build.spell_level(heroes[2].build,'SP_003') == 7)
    print(('PASS %s tick=%d %s inputs=%s grants=10 p1=5 p2=5 queues=0/0'):format(
        event, tick, sequence, reverse and 'chest-first' or 'event-first'))
end

for _, event in ipairs({'EV_001','EV_002','EV_004'}) do
    collide(event, false, nil, 'level2,level3,event,relic,attune')
    collide(event, true, nil, 'level2,level3,event,relic,attune')
end
collide('EV_004', false, {'event','level','attune','relic'}, 'event,level2,level3,attune,relic')
collide('EV_001', true, {'relic','level','attune','event'}, 'relic,level2,level3,attune,event')
