-- Full clock, ordinary waves and actual choices. The party starts with a fresh account in this project.
local Check={}
function Check.start(ctx)
    local seen={}
    local function capture(label,repeatable)
        if (seen[label] and not repeatable) or arg.lua_mifa_capture~='yes' then return end
        seen[label]=true
        local delay=(label=='tongue' or label=='whirl') and .45 or .20
        y3.timer.wait(delay,function()
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('frost_%s_p%d_%s'):format(ctx.run,p:get_id(),label),1280,720)
            end)
        end)
    end
    require('mifa_native_scenario').start(ctx,'FROST',1150,function(wait,await,check,owners)
        owners('camp_ready',function()
            return ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible and ctx.account.ready()
        end)
        capture('camp');wait(7)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'departure')
        check('frost_court',ctx.layout.map_id=='MP_002' and ctx.tick()<100)
        local unit=ctx.combat.hero(1).unit
        for _,id in ipairs({'spawn','rescue','event_west','event_east','boss'}) do
            local v=ctx.layout.regions[id]
            check('reachable_'..id,ctx.layout.contains(v.x,v.y,40) and unit:can_walk_to(unit:get_point(),ctx.point(v.x,v.y)))
        end
        local r=ctx.layout.obstacles[1]
        check('rock_blocked',not unit:can_walk_to(unit:get_point(),ctx.point(r.x,r.y)))
        wait(20);capture('field');wait(8)
        -- Screenshot runs need the rendered frame to keep pace with the native match clock.
        local speed=arg.lua_mifa_capture=='yes' and 1 or 4
        require('mifa_expedition_check').survey(ctx,wait,check,true,{speed=speed})
        y3.game.set_game_speed(1)
        check('brood_selected',ctx.boss.state().actor.kind=='BS_002')
        capture('boss')
        require('mifa_boss_check').fight(ctx,wait,check,{skip_screenshots=true})
        owners('saved_results',function(id)
            local s=ctx.training.state(id)
            local v=ctx.round_view.inspect()
            return s.phase=='result' and s.save_status=='saved' and s.result.outcome=='win' and
                s.result.reason=='boss_defeated' and v.visible and v.reason:find('囊腹吞母',1,true)~=nil
        end)
        wait(20);capture('result');wait(90)
        owners('return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
        await(function() return ctx.round()==2 and ctx.training.phase()=='prepare' end,130,'camp')
        check('fresh',ctx.tick()==0 and not ctx.boss.state().active and not ctx.frost.state().active)
        wait(40);capture('back');wait(65)
    end)
    return function(event,detail)
        if event=='BROOD_WARN' then capture(detail:match('kind=(%w+)'),true) end
    end
end
return Check
