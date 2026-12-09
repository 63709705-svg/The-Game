-- A fresh pair of renderers reopens the same two native test accounts after a ground click.
local Check={}

function Check.start(ctx)
    local phase=arg.lua_mifa_first_guide
    local writing=phase=='write'
    local stage='camp'
    local function profile(id)
        local account=ctx.account.snapshot(id)
        return account and account.status=='ready' and account.profile
    end
    local function capture(id)
        if arg.lua_mifa_capture=='yes' then
            local stem=('firstguide_%s_p%d_%s'):format(ctx.run,id,stage)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',stem,1280,720)
            ctx.record('GUIDE_CAPTURE',('seat=%d stage=%s file=%s.png'):format(id,stage,stem))
        end
    end
    y3.game:event('本地-鼠标-按下','RIGHT',function(_,data)
        local p=data.pointing_world_pos
        ctx.record('GUIDE_POINTER',('seat=%d stage=%s ground=%d swallowed=%s world_x=%.2f world_y=%.2f')
            :format(data.player:get_id(),stage,p and 1 or 0,tostring(data.is_click_swallowed_by_ui),
                p and p:get_x() or 0,p and p:get_y() or 0))
    end)
    require('mifa_native_scenario').start(ctx,'FIRSTGUIDE',120,function(wait,await,check,owners)
        ctx.record('GUIDE_OPEN','phase='..phase..' profile='..arg.lua_mifa_guide_profile)
        owners('native_account_load',function(seat)
            local p=profile(seat)
            if #ctx.roster()~=2 or ctx.training.phase()~='prepare' or not ctx.round_view.inspect().visible
                or not p or p.first_move_done~=(not writing and seat==1) then return false end
            ctx.record('GUIDE_LOAD',('seat=%d completed=%d revision=%d'):format(seat,p.first_move_done and 1 or 0,p.revision))
            return true
        end)
        owners('depart',function(seat) return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,120,'battle_start_timeout')
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        for _,enemy in ipairs(ctx.combat.enemies()) do ctx.combat.remove(enemy,'first_guide_setup') end
        wait(10)
        local origins={}
        for seat=1,2 do
            local p=ctx.hero(seat):get_point()
            origins[seat]={x=p:get_x(),y=p:get_y()}
            ctx.hero(seat):event('单位-接收命令',function(_,data)
                if tonumber(data.cmd_type)==1 and data.point then
                    ctx.record('GUIDE_ORDER',('seat=%d stage=%s world_x=%.2f world_y=%.2f')
                        :format(seat,stage,data.point:get_x(),data.point:get_y()))
                end
            end)
        end
        local function inspect(name,p1_done)
            stage=name
            owners(name,function(seat)
                local p=profile(seat)
                local visible=ctx.growth_view.inspect().move_guide_visible
                local expected=seat==1 and p1_done
                if not p or p.first_move_done~=expected or visible~=not expected then return false end
                ctx.record('GUIDE_STATE',('stage=%s seat=%d completed=%d visible=%d revision=%d')
                    :format(stage,seat,expected and 1 or 0,visible and 1 or 0,p.revision))
                capture(seat)
                return true
            end)
        end
        if writing then
            inspect('before',false)
            stage='ground'
            ctx.record('GUIDE_READY','seat=1 width=1600 height=900 x=955 y=485')
            await(function() return profile(1).first_move_done end,1350,'right_click_did_not_complete_P1')
            inspect('after',true)
        else
            inspect('reopened',true)
        end
        wait(10)
        for seat=1,2 do
            local p=ctx.hero(seat):get_point()
            local distance=math.sqrt((p:get_x()-origins[seat].x)^2+(p:get_y()-origins[seat].y)^2)
            check('distance_P'..seat,(writing and seat==1)==(distance>.1),
                ('seat=%d distance=%.3f'):format(seat,distance))
        end
    end)
end
return Check
