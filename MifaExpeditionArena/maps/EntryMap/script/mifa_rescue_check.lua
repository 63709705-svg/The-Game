-- A single native Y3 client and up to three additional combat seats exercise
-- production deaths, proximity, shared charges, control transfer and damage.
local Check = {}

function Check.start(ctx)
    local combat, enemies, growth = ctx.combat, ctx.enemies, ctx.growth
    local rescue, ghost = ctx.rescue, ctx.ghost
    local hero, attacker
    local phases, passed, failed = 0, 0, 0

    local function wait(n)
        for _ = 1, n do coroutine.yield() end
    end
    local function await(predicate, limit, message)
        for _ = 1, limit do
            if predicate() then return end
            wait(1)
        end
        assert(predicate(), message)
    end
    local function check(name, ok, evidence)
        if ok then passed = passed + 1 else failed = failed + 1 end
        ctx.record('RESCUE_CASE', ('name=%s pass=%d %s'):format(name, ok and 1 or 0, evidence or ''))
    end
    local function place(unit, x, y)
        unit:stop()
        unit:set_point(ctx.point(x, y), false)
    end
    local function spawn(x, y, kind, mobile)
        local opts = {kind=kind or 'EN_001', hp=100, fixture=true, stationary=not mobile}
        local unit, reason = enemies.spawn(x, y, opts)
        if not unit and reason == 'unwalkable' then
            -- Native pathfinding can reject a point occupied by a ghost or its rescuer.
            -- Stage the fixture in open terrain before placing it at the intended contact.
            for _, p in ipairs({{400,-300},{-440,190},{100,-600},{550,480}}) do
                unit, reason = enemies.spawn(p[1], p[2], opts)
                if unit then
                    place(unit.unit, x, y)
                    break
                end
            end
        end
        return assert(unit, reason)
    end
    local function phase(name)
        if phases > 0 then ctx.reset() end
        phases = phases + 1
        hero = assert(combat.hero(1))
        place(hero.unit, 0, 0)
        attacker = spawn(0, -320)
        ctx.record('RESCUE_PHASE', 'name=' .. name)
    end
    local function mate(id, x, y)
        local u = assert(y3.unit.create_unit(hero.player, hero.unit:get_key(), ctx.point(x, y), 0))
        u:add_state('禁止普攻')
        u:add_state('禁止施法')
        return combat.register_hero({id=id, player=hero.player, unit=u})
    end
    local function down(h)
        assert(combat.melee(attacker, h, 200, 2600), 'setup lethal hit rejected')
        assert(ghost.unit(h.id), 'native death did not enter ghost')
    end
    local function target(id)
        return rescue.state().targets[id]
    end
    local function progress(id)
        local entry = target(id)
        return entry and entry.progress or 0
    end
    local function capture(suffix)
        if arg.lua_mifa_capture == 'yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures', 'rescue_' .. ctx.run .. '_' .. suffix, 1600, 900)
        end
    end
    local function choose(id, option)
        local state = growth.choice_state(id)
        assert(state.active and growth.submit(id, state.round, state.batch_id, state.reward_id, option, 'ui'))
    end

    local function recovery()
        phase('recovery')
        local helper, other = mate(2, 700, 0), mate(3, -700, 0)
        local initial = rescue.state()
        check('round_defaults', initial.remaining == 2 and initial.required == 60
            and initial.radius == 240 and initial.shield_ticks == 20 and not next(initial.targets))
        down(hero)
        local avatar = ghost.unit(1)
        place(avatar, 0, 0)
        -- Move the ghost away from its corpse: the range and return point must follow it.
        place(avatar, 0, 360)
        place(helper.unit, 0, 65)
        wait(5)
        check('circle_tracks_ghost', target(1) and target(1).unit == avatar and progress(1) == 0
            and math.abs(target(1).y - 360) < 2 and rescue.state().remaining == 2)
        place(helper.unit, 120, 360)
        await(function() return progress(1) >= 12 end, 18, 'single rescuer did not channel')
        local partial = progress(1)
        place(helper.unit, 0, 75)
        wait(3)
        check('leaving_ring_clears_progress', partial == 12 and progress(1) == 0
            and rescue.state().remaining == 2, 'partial=' .. partial)
        place(helper.unit, 130, 360)
        place(other.unit, -130, 360)
        local start = ctx.tick()
        wait(25)
        check('two_helpers_share_one_clock', target(1) and target(1).helpers == 2
            and progress(1) == ctx.tick() - start and progress(1) == 25 and hero.life == 1,
            ('ticks=%d progress=%d'):format(ctx.tick()-start, progress(1)))
        local hud = ctx.rescue_view.inspect()
        local ring = hud.targets[1]
        check('native_ring_and_progress_match', hud.quota_visible and hud.remaining == 2 and ring
            and ring.visible and ring.radius == 240 and math.abs(ring.ratio-25/60) < 0.015
            and ring.progress_text:find('施救中', 1, true),
            ('segments=%d ratio=%.3f'):format(ring and ring.ring_segments or 0, ring and ring.ratio or 0))
        capture('progress')
        -- A natural pair of kills opens the team upgrade during the rescue.
        for _, kind in ipairs({'EN_001','EN_005'}) do
            spawn(0, 360, kind).unit:kill_by(helper.unit)
        end
        await(growth.paused, 12, 'no upgrade pause')
        local frozen, tick = progress(1), ctx.tick()
        wait(25)
        check('choice_freezes_channel', growth.paused() and progress(1) == frozen and ctx.tick() == tick
            and rescue.state().remaining == 2, ('progress=%d control_ticks=25'):format(frozen))
        choose(1, 'UG_006')
        choose(2, 'UG_007')
        choose(3, 'UG_008')
        await(function() return hero.life == 2 end, 68 - frozen, 'native rescue did not revive hero')
        local actual = hero.unit:get_point()
        local hp = hero.unit:get_hp()
        local completed = ctx.tick()
        check('revives_once_at_ghost', not ghost.unit(1) and not avatar:is_exist() and ctx.hero(1) == hero.unit
            and combat.alive(hero) and hero.deaths == 1 and rescue.state().remaining == 1 and not target(1)
            and hp == 50 and math.abs(actual:get_x()) < 2 and math.abs(actual:get_y()-360) < 2,
            ('hp=%.2f x=%.2f y=%.2f life=%d avatar_exists=%d control=%d'):format(hp,
                actual:get_x(), actual:get_y(), hero.life, avatar:is_exist() and 1 or 0, ctx.hero(1)==hero.unit and 1 or 0))
        hud = ctx.rescue_view.inspect()
        local revive_fx_live = ctx.rescue_view.inspect_effect(1) == true
        check('native_return_feedback', hud.quota_visible and hud.remaining == 1 and not hud.targets[1]
            and hud.feedback[1] and hud.feedback[1]:find('50%', 1, true))
        local blocked = combat.melee(attacker, hero, 7, 2600)
        check('shield_blocks_immediately', not blocked and hero.unit:has_state('无敌') and hero.unit:get_hp() == 50)
        wait(1)
        capture('revived')
        place(helper.unit, 630, 500)
        place(other.unit, -630, 400)
        for _, kind in ipairs({'EN_005','EN_005','EN_001'}) do
            spawn(actual:get_x(), actual:get_y(), kind).unit:kill_by(helper.unit)
        end
        await(growth.paused, 10, 'no shield-pause upgrade')
        local shield_tick = ctx.tick()
        wait(25)
        check('choice_freezes_shield', ctx.tick() == shield_tick and hero.unit:has_state('无敌')
            and not combat.melee(attacker, hero, 7, 2600), 'control_ticks=25')
        -- Let the 1.4-second native revival effect expire during the same open choice.
        wait(20)
        local revive_fx_expired = ctx.tick() == shield_tick and ctx.rescue_view.inspect_effect(1) == false
        choose(1, 'UG_007')
        choose(2, 'UG_006')
        choose(3, 'UG_008')
        await(function() return ctx.tick() >= completed + 19 end, 26, 'shield clock did not resume')
        check('shield_covers_final_tick', hero.unit:has_state('无敌') and not combat.melee(attacker, hero, 7, 2600)
            and hero.unit:get_hp() == 50, 'elapsed=' .. (ctx.tick()-completed))
        wait(1)
        check('shield_expires_then_damage_returns', not hero.unit:has_state('无敌') and combat.targetable(hero)
            and combat.melee(attacker, hero, 7, 2600) and hero.unit:get_hp() == 43,
            'elapsed=' .. (ctx.tick()-completed))
        check('revive_fx_expires_during_choice_then_retires', revive_fx_live and revive_fx_expired
            and ctx.rescue_view.inspect_effect(1) == nil,
            ('born_live=%s paused_expired=%s elapsed=%d'):format(tostring(revive_fx_live),
                tostring(revive_fx_expired), ctx.tick()-completed))
        local dummy = spawn(250, 360)
        local bolt = assert(combat.cast(hero, dummy))
        await(function() return bolt.resolved end, 14, 'revived hero shot was not resolved')
        check('restored_build_deals_upgraded_damage', growth.state().level == 3
            and math.abs(bolt.damage - 11) < 0.01 and dummy.unit:get_hp() == 89 and hero.life == 2)
        local before = hero.unit:get_point()
        ctx.set_local_key('W', true, 'injected')
        wait(22)
        ctx.set_local_key('W', false, 'injected')
        wait(3)
        local after = hero.unit:get_point()
        local distance = before:get_distance_with(after)
        check('wasd_drives_restored_body', ctx.hero(1) == hero.unit and distance > 70, ('distance=%.2f'):format(distance))
    end

    local function competition()
        phase('last_charge')
        local a, b, first = mate(2, 980, 0), mate(3, 1150, 0), mate(4, 100, 0)
        down(first)
        await(function() return first.life == 2 end, 66, 'setup rescue did not spend the first charge')
        check('first_rescue_uses_one_charge', rescue.state().remaining == 1 and first.unit:get_hp() == 50)
        place(first.unit, -980, 0)
        place(a.unit, 100, 25)
        place(b.unit, -100, -25)
        down(a)
        down(b)
        await(function() return progress(2) == 59 end, 65, 'both rescues did not approach commit')
        check('both_ready_for_last_charge', progress(3) == 59 and rescue.state().remaining == 1,
            ('a=%d b=%d remaining=%d'):format(progress(2), progress(3), rescue.state().remaining))
        wait(3)
        check('same_tick_deterministic_single_spend', combat.alive(a) and a.life == 2 and b.life == 1
            and b.ghost and rescue.state().remaining == 0 and not ghost.ended())
        wait(65)
        check('no_revival_with_empty_budget', rescue.state().remaining == 0 and progress(3) == 0 and b.ghost and b.life == 1)
        local hud = ctx.rescue_view.inspect()
        check('native_exhausted_feedback', hud.quota_visible and hud.remaining == 0 and hud.targets[3]
            and hud.targets[3].progress_text:find('额度已用尽', 1, true) and hud.targets[3].ratio == 0)
    end

    local function last_helper()
        phase('last_helper')
        local helper = mate(2, 700, 0)
        local crawler = spawn(80, 70, 'EN_001', true)
        down(hero)
        helper.unit:set_hp(5)
        -- AI scans every five combat ticks. Put tick 60 of the rescue on that scan.
        await(function() return ctx.tick() > 0 and ctx.tick()%5 == 0 end, 8, 'AI cadence alignment')
        place(helper.unit, 100, 0)
        await(function() return progress(1) == 59 end, 64, 'last helper never reached tick 59')
        check('last_helper_at_commit_boundary', (ctx.tick()+1)%5 == 0 and rescue.state().remaining == 2,
            'progress=' .. progress(1))
        enemies.set_ai(true)
        await(ghost.ended, 3, 'last rescuer death must beat channel completion')
        wait(5)
        check('last_helper_death_wins_over_commit', helper.deaths == 1 and helper.last_source == crawler.id
            and hero.life == 1 and rescue.state().remaining == 2 and ghost.state().living == 0)
    end

    local function departure()
        phase('departure')
        local helper, reserve = mate(2, 100, 0), mate(3, 800, 0)
        down(hero)
        await(function() return progress(1) == 7 end, 12, 'no partial channel')
        assert(combat.leave_seat(2, 'fixture_leave'))
        wait(3)
        check('rescuer_departure_interrupts', progress(1) == 0 and target(1).helpers == 0
            and helper.departed and rescue.state().remaining == 2)
        place(reserve.unit, 100, 0)
        await(function() return progress(1) == 7 end, 12, 'reserve rescuer cannot restart')
        assert(combat.leave_seat(1, 'fixture_leave'))
        wait(3)
        check('target_departure_cancels', not target(1) and not ghost.unit(1) and rescue.state().remaining == 2
            and not ghost.ended())
        phase('new_round')
        wait(66)
        check('new_round_clears_pending_rescues', rescue.state().remaining == 2 and not next(rescue.state().targets)
            and hero.life == 1 and combat.alive(hero) and not combat.hero(2) and not hero.unit:has_state('无敌'))
    end

    local runner = coroutine.create(function()
        recovery()
        competition()
        last_helper()
        departure()
    end)
    local timer
    timer = y3.timer.loop(0.05, function()
        local ok, err = coroutine.resume(runner)
        if not ok then
            failed = failed + 1
            ctx.record('RESCUE_ERROR', 'detail=' .. tostring(err):gsub('%s', '_'))
        end
        if not ok or coroutine.status(runner) == 'dead' then
            timer:remove()
            ctx.record('RESCUE_END', ('cases=%d failures=%d'):format(passed+failed, failed))
            y3.timer.wait(2, function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
end

return Check
