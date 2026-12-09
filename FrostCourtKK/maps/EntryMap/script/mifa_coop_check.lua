-- One Y3 client. Additional seats here are local test units registered through combat.
local Check = {}

function Check.start(ctx)
    local combat, enemies, growth, ghost = ctx.combat, ctx.enemies, ctx.growth, ctx.ghost
    local hero = assert(combat.hero(1))
    local phases, passed, failed = 0, 0, 0
    local counts = {}

    local function wait(ticks)
        for _ = 1, ticks do coroutine.yield() end
    end
    local function await(condition, limit, message)
        for _ = 1, limit do
            if condition() then return end
            wait(1)
        end
        assert(condition(), message)
    end
    local function check(name, ok, details)
        if ok then passed = passed + 1 else failed = failed + 1 end
        ctx.record('COOP_CASE', ('name=%s pass=%d %s'):format(name, ok and 1 or 0, details or ''))
    end
    local function phase(name)
        if phases > 0 then ctx.reset() end
        phases = phases + 1
        counts = {}
        hero = assert(combat.hero(1))
        ctx.record('COOP_PHASE', 'name=' .. name)
    end
    local function place(unit, x, y)
        unit:stop()
        unit:set_point(ctx.point(x, y), false)
    end
    local function xy(unit)
        local p = unit:get_point()
        return p:get_x(), p:get_y()
    end
    local function teammate(id, x, y)
        local unit = assert(y3.unit.create_unit(hero.player, hero.unit:get_key(), ctx.point(x, y), 0))
        unit:add_state('禁止普攻')
        unit:add_state('禁止施法')
        return combat.register_hero({id=id, unit=unit, player=hero.player})
    end
    local function spawn(x, y, kind, stationary)
        return assert(enemies.spawn(x, y, {kind=kind or 'EN_001', hp=100, fixture=true, stationary=stationary ~= false}))
    end
    local function shot(target)
        local result = assert(combat.cast(hero, target))
        await(function() return result.resolved end, 32, 'orb did not hit')
        return result
    end
    local function capture(suffix)
        if arg.lua_mifa_capture == 'yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures', 'coop_' .. ctx.run .. '_' .. suffix, 1600, 900)
        end
    end
    local function choose(id, option)
        local state = growth.choice_state(id)
        assert(state.active and state.reward_id, 'seat has no active reward')
        assert(growth.submit(id, state.round, state.batch_id, state.reward_id, option, 'ui'))
    end
    local function contacts()
        phase('projectile')
        place(hero.unit, 0, 0)
        local back = teammate(2, 170, 0)
        local front = teammate(3, 140, 0)
        local fourth = teammate(4, 0, 450)
        local enemy = spawn(500, 0)
        wait(3)
        check('only_aims_at_enemies', not combat.cast(hero, front) and not combat.cast(hero, hero))
        local first = shot()
        wait(12)
        check('first_ally_blocks_once', first.target == enemy and front.unit:get_hp() == 99
            and back.unit:get_hp() == 100 and enemy.unit:get_hp() == 100 and hero.unit:get_hp() == 100
            and fourth.unit:get_hp() == 100 and #combat.projectiles() == 0 and counts.FRIENDLY_FIRE == 1,
            ('front=%.3f back=%.3f enemy=%.3f self=%.3f'):format(front.unit:get_hp(), back.unit:get_hp(), enemy.unit:get_hp(), hero.unit:get_hp()))
        place(front.unit, 200, 42)
        place(back.unit, 0, -450)
        shot(enemy)
        check('outside_base_radius', front.unit:get_hp() == 99 and enemy.unit:get_hp() == 90)
        assert(combat.apply_upgrade(hero, 'UG_006'))
        assert(combat.apply_upgrade(hero, 'UG_007'))
        shot(enemy)
        check('scaled_friendly_damage_and_radius', math.abs(front.unit:get_hp() - 97.9) < 0.015
            and enemy.unit:get_hp() == 90, ('ally_hp=%.4f'):format(front.unit:get_hp()))
        local closer = spawn(90, 0)
        shot(enemy)
        check('nearer_enemy_blocks', closer.unit:get_hp() == 89 and enemy.unit:get_hp() == 90
            and math.abs(front.unit:get_hp() - 97.9) < 0.015)
    end
    local function after_death()
        phase('ghost')
        place(hero.unit, 0, 0)
        local function drop(x, y, kind)
            local mob = spawn(x, y, kind)
            mob.unit:kill_by(hero.unit)
        end
        drop(0, 0, 'EN_001')
        drop(0, 0, 'EN_005')
        await(growth.paused, 12, 'first choice did not open')
        choose(1, 'UG_006')
        wait(3)
        local other = teammate(2, -700, 0)
        local extra_drops = {spawn(-100, 340, 'EN_005'), spawn(-130, 490, 'EN_005')}
        local far = spawn(620, 160)
        local pursuer = spawn(0, -100, 'EN_001', false)
        enemies.set_ai(true)
        await(function() return enemies.target(pursuer) == hero end, 15, 'missing initial player lock')
        local victim = spawn(400, 0)
        local kill = assert(combat.cast(hero, victim))
        -- Use a genuine spell death for the shard the ghost will collect.
        victim.unit:set_hp(10)
        await(function() return kill.resolved and #growth.orbs() == 1 end, 30, 'no shard from projectile kill')
        local shard = growth.orbs()[1]
        local x, y = xy(pursuer.unit)
        local hx, hy = xy(hero.unit)
        local reach = math.sqrt((x-hx)^2 + (y-hy)^2) + 20
        local hit = combat.melee(pursuer, hero, 150, reach)
        local repeated = combat.melee(pursuer, hero, 150, reach)
        await(function() return ghost.unit(1) ~= nil end, 12, 'missing ghost body')
        local body = ghost.unit(1)
        check('one_ghost_for_two_lethal_hits', hit and not repeated and hero.deaths == 1
            and counts.GHOST_ENTER == 1 and ctx.hero(1) == body and body:is_alive() and hero.ghost)
        check('keeps_level_and_build', growth.state().level == 2 and math.abs(combat.spell_stats(hero).damage - 11) < 0.01)
        await(function() return enemies.target(pursuer) == other end, 20, 'enemy did not switch to survivor')
        check('ghost_cannot_attack_or_draw_aggro', not combat.targetable(hero) and not combat.cast(hero, pursuer)
            and enemies.target(pursuer) == other and not ghost.state().ended)
        enemies.set_ai(false)
        local start_x, start_y = xy(body)
        local sx, sy = shard.x - start_x, shard.y - start_y
        check('outside_pickup_radius_before_walk', sx*sx + sy*sy > 240^2 and growth.state().total == 10)
        ctx.set_local_key('W', true, 'injected')
        await(function() return growth.state().total == 14 end, 100, 'ghost WASD did not reach shard')
        ctx.set_local_key('W', false, 'injected')
        wait(3)
        local end_x, end_y = xy(body)
        check('ghost_walks_and_collects', (end_x-start_x)^2 + (end_y-start_y)^2 > 100^2 and #growth.orbs() == 0
            and growth.state().xp == 4 and ctx.hero(1) == body,
            ('id=%s from_x=%.2f from_y=%.2f to_x=%.2f to_y=%.2f xp=%d'):format(shard.id, start_x, start_y, end_x, end_y, growth.state().total))
        capture('ghost')
        -- Two more drops put the team over the next threshold while seat one is still a ghost.
        for _, mob in ipairs(extra_drops) do
            place(mob.unit, end_x, end_y + 35)
            mob.unit:kill_by(other.unit)
        end
        await(growth.paused, 12, 'no upgrade for ghost')
        choose(1, 'UG_008')
        choose(2, 'UG_007')
        wait(2)
        check('ghost_can_choose_independently', hero.ghost and not growth.paused() and growth.state().level == 3
            and math.abs(combat.spell_stats(hero).frequency - 1.09) < 0.001
            and math.abs(combat.spell_stats(hero).damage - 11) < 0.01 and combat.spell_stats(other).frequency == 1)
        -- The missile must be able to pass through the real ghost's position.
        place(other.unit, end_x - 160, end_y)
        place(far.unit, end_x + 260, end_y)
        combat.remove(pursuer, 'fixture_finished')
        local bolt = assert(combat.cast(other, far))
        await(function() return bolt.resolved end, 18, 'shot past ghost did not resolve')
        check('projectile_passes_real_ghost', far.unit:get_hp() == 90 and hero.deaths == 1 and not counts.FRIENDLY_FIRE)
    end
    local function solo()
        phase('single_player_defeat')
        -- Move into range of an existing shard on the same scan tick as a lethal native AI attack.
        local carrier = spawn(340, 0)
        carrier.unit:kill_by(hero.unit)
        local shard = assert(growth.orbs()[1])
        local hitter = spawn(460, 0, 'EN_001', false)
        await(function() return ctx.tick() >= 9 end, 12, 'solo setup has no combat clock')
        place(hero.unit, shard.x, shard.y)
        place(hitter.unit, shard.x+35, shard.y)
        hero.unit:set_hp(5)
        enemies.set_ai(true)
        await(function() return ghost.state().ended end, 36, 'single player did not lose on lethal damage')
        wait(15)
        ctx.set_local_key('W', true, 'injected')
        wait(8)
        ctx.set_local_key('W', false, 'injected')
        check('solo_last_death_ends_once', #ctx.roster() == 1 and not combat.hero(2) and hero.deaths == 1
            and counts.PARTY_DEFEAT == 1 and not combat.alive(hero) and not combat.cast(hero, hitter)
            and ghost.state().ended and #combat.enemies() == 0,
            ('living=%d defeats=%d'):format(ghost.state().living, counts.PARTY_DEFEAT or 0))
        check('no_pickup_on_defeat_tick', counts.XP_ORB_DROP == 1 and not counts.XP_PICKUP
            and growth.state().total == 0 and #growth.orbs() == 0, 'shard=' .. shard.id)
        local avatar = ghost.unit(1)
        local life = hero.life
        hero.unit:reborn(ctx.point(shard.x, shard.y))
        wait(4)
        check('native_revival_cannot_reopen_defeat', counts.HERO_REVIVE_IGNORED == 1 and not counts.HERO_REVIVED
            and ghost.state().ended and counts.PARTY_DEFEAT == 1 and hero.life == life and ctx.hero(1) == avatar
            and not combat.alive(hero))
        capture('defeat')
    end
    local routine = coroutine.create(function()
        contacts()
        after_death()
        solo()
    end)
    local timer
    timer = y3.timer.loop(0.05, function()
        local ok, err = coroutine.resume(routine)
        if not ok then
            failed = failed + 1
            ctx.record('COOP_ERROR', 'detail=' .. tostring(err):gsub('%s', '_'))
        end
        if not ok or coroutine.status(routine) == 'dead' then
            timer:remove()
            ctx.record('COOP_END', ('cases=%d failures=%d'):format(passed + failed, failed))
            y3.timer.wait(2, function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
    return function(event)
        counts[event] = (counts[event] or 0) + 1
    end
end

return Check
