-- A solo native chest with the same three cards seen on the field in the two-seat flower room.
local Check={}
local Relics=require 'mifa_relics'
local cards={'RL_004','RL_010','RL_015'}
function Check.start(ctx)
    assert(ctx.expected_players==1)
    local role=ctx.role_view or {inspect=ctx.round_view.inspect_roles,test_native_click=ctx.round_view.test_native_click}
    local function shot(mark)
        assert(arg.lua_mifa_capture=='yes')
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('relicface_%s_%s'):format(ctx.run,mark),1280,720)
    end
    require('mifa_native_scenario').start(ctx,'RELICFACE',160,function(wait,await,check,owners)
        y3.player.with_local(function(p)
            y3.ui.set_screen_resolution(p,1280,720)
        end)
        owners('camp',function(id)
            return ctx.round_view.inspect().visible and (ctx.role_selection.chosen(id) or role.inspect().visible)
        end)
        owners('pick_role',function(id)return ctx.role_selection.chosen(id) or role.test_native_click('CH_001') end)
        await(function()return ctx.training.state(1).can_start end,120,'selected_role')
        wait(10)
        await(function()
            if ctx.training.phase()=='battle' then return true end
            y3.player.with_local(function() ctx.round_view.test_native_click('start') end)
        end,120,'battle')
        ctx.enemies.set_ai(false)
        ctx.enemies.set_spawning(false)
        local hero=ctx.combat.hero(1)
        await(function()return ctx.chest.target() end,1250,'first_natural_box')
        local box=ctx.chest.target()
        check('first_natural_box',box.source=='natural','id='..box.id..' at='..ctx.tick())
        hero.unit:stop()
        hero.unit:set_point(ctx.point(box.x,box.y),false)
        await(function()return ctx.growth.paused() and ctx.choice_view.inspect().button_count==3 end,40,'visible_choices')
        wait(12)
        local ui=ctx.choice_view.inspect()
        ctx.record('RELICFACE_VIEWPORT',('requested=1280x720 actual=%dx%d'):format(ui.width,ui.height))
        for i,id in ipairs(cards) do
            local b=ui.buttons[i]
            local preview=Relics.preview(hero.build,id,1)
            check('content_'..id,b and b.visible and b.id==id and b.name==Relics.cards[id].name
                and b.description==Relics.cards[id].note and b.values==preview.display_value,
                ('slot=%d name=%s note=%s values=%s'):format(i,b.name,b.description,b.values))
        end
        y3.player.with_local(function() shot('offer') end)
        wait(14)
        owners('pick_third',function() return ctx.choice_view.test_native_click(3) end)
        await(function()return ctx.growth.has_relic(1,'RL_015') and not ctx.growth.paused() end,100,'receipt')
        check('only_selected_relic',not ctx.growth.has_relic(1,'RL_010') and not ctx.growth.has_relic(1,'RL_004'),'option=RL_015 receipt=1')
        wait(3)
        y3.player.with_local(function() shot('picked') end)
        wait(8)
    end)
end
return Check
