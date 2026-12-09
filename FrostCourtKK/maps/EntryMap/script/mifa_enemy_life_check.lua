-- Verify that a fresh logical enemy can safely use a retired ordinary enemy's native unit.
local Check={}
function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'ENEMYLIFE',260,function(wait,await,check,owners)
        local function state() return ctx.training.state(1) end
        await(function() return state().can_start end,240,'initial camp account not ready')
        owners('start',function() return ctx.round_view.test_native_click('start') end)
        await(function() return state().phase=='battle' and ctx.tick()>0 end,160,'battle did not start')
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        local hero=assert(ctx.combat.hero(1))
        local p=hero.unit:get_point()
        local x,y=p:get_x(),p:get_y()
        local function spawn(kind)
            for _,site in ipairs(ctx.layout.enemy_spawn_points) do
                local a=ctx.enemies.spawn(site.x,site.y,{kind=kind,hp=2,stationary=true})
                if a then
                    local birth=a.unit:get_point()
                    assert((birth:get_x()-site.x)^2+(birth:get_y()-site.y)^2<=70^2,'wrong native spawn site')
                    a.unit:set_point(ctx.point(x+100,y),false)
                    return a
                end
            end
            error('no ordinary spawn site for '..kind)
        end
        local xp=0
        local function hit_and_retire(a)
            assert(ctx.combat.cast(hero,a))
            await(function() return a.death_recorded and a.xp_orb_id end,150,'no death and drop')
            local amount=a.kind=='EN_001' and 4 or 6
            xp=xp+amount
            local again,why=ctx.growth.on_enemy_death(a,x,y)
            assert(not again and why=='already_dropped')
            await(function() return ctx.growth.state().total==xp end,180,'wrong XP after natural pickup')
            wait(24)
            check('one_death_and_drop',a.hits==1 and a.deaths==1 and not ctx.combat.alive(a),
                ('actor=%d xp=%d native=%d'):format(a.id,xp,a.unit:get_id()))
        end
        local first=spawn('EN_001')
        hit_and_retire(first)
        local fresh=spawn('EN_001')
        check('ordinary_unit_reborn',first.unit==fresh.unit and first.id~=fresh.id and fresh.hits==0 and
            fresh.deaths==0 and ctx.combat.targetable(fresh) and fresh.unit:get_hp()==2 and
            not fresh.unit:has_state('隐藏') and not fresh.unit:has_state('禁止移动') and
            fresh.unit:has_state('禁止普攻') and fresh.unit:has_state('禁止施法'))
        local ok,reason=ctx.combat.resolve('old_life_spell','spell',hero,first,2)
        assert(not ok and reason=='stale_actor' and fresh.unit:get_hp()==2)
        ok,reason=ctx.combat.melee(first,hero,2,320)
        assert(not ok and reason=='stale_actor')
        local before=fresh.unit:get_point()
        fresh.unit:move_to_pos(ctx.point(x+240,y))
        await(function() local now=fresh.unit:get_point();return (now:get_x()-before:get_x())^2+(now:get_y()-before:get_y())^2>100 end,
            80,'reborn enemy could not move')
        fresh.unit:stop()
        fresh.unit:set_point(ctx.point(x+100,y),false)
        check('old_receipts_blocked_and_new_life_moves',true)
        fresh.unit:kv_save('MifaForeignLife',1)
        hit_and_retire(fresh)
        local third=spawn('EN_001')
        await(function() return not fresh.unit:is_exist() end,40,'dirty native unit survived replacement')
        check('foreign_kv_rejected',third.unit~=fresh.unit and not third.unit:kv_has('MifaForeignLife'))
        third.unit:add_state('禁止移动')
        hit_and_retire(third)
        local clean=spawn('EN_001')
        check('foreign_move_lock_cleared',clean.id~=third.id and not clean.unit:has_state('禁止移动') and
            ctx.combat.targetable(clean),'same_native='..(clean.unit==third.unit and '1' or '0'))
        clean.unit:set_point(ctx.point(x,y+320),false)
        local spit=spawn('EN_005')
        local token=('r%d.v%d.1'):format(ctx.round(),spit.id)
        assert(ctx.combat.open_ranged(spit,token))
        hit_and_retire(spit)
        local next_spit=spawn('EN_005')
        await(function() return not spit.unit:is_exist() end,40,'former ranged owner not removed')
        check('pending_bolt_prevents_reuse',spit.unit~=next_spit.unit and not spit.unit:is_exist())
        local hp=hero.unit:get_hp()
        assert(ctx.combat.ranged(spit,hero,2,token))
        local repeat_ok=ctx.combat.ranged(spit,hero,2,token)
        check('old_bolt_only_charged_once',not repeat_ok and hero.unit:get_hp()==hp-2 and next_spit.hits==0)
        hero.unit:kill_by(clean.unit)
        await(function() return state().phase=='result' and state().save_status=='saved' end,320,'native defeat not saved')
        wait(58)
        for attempt=1,3 do
            if ctx.round()==2 then break end
            await(function()
                local button=ctx.round_view.inspect().buttons['return']
                return state().can_return and button and button.visible and button.enabled
            end,120,'saved result button unavailable')
            owners('return_touch_'..attempt,function() return ctx.round_view.test_native_click('return') end)
            for _=1,40 do
                if ctx.round()==2 then break end
                wait(1)
            end
        end
        await(function() return ctx.round()==2 and state().can_start end,240,'return to fresh camp failed')
        check('return',true)
        check('camp_clean',#ctx.combat.enemies()==0 and #ctx.growth.orbs()==0 and
            not clean.unit:is_exist() and not next_spit.unit:is_exist() and ctx.account.snapshot(1).profile.balance==40)
    end)
end
return Check
