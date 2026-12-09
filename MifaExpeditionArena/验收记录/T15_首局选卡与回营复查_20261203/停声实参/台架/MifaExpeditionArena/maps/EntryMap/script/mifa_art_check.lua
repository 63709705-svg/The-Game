-- The solo campaign uses real-time play, ordinary movement and rendered reward buttons.
-- Edge cases run in a separate four-client match and cannot change the campaign.
local Check={}
function Check.start(ctx)
    local counts={}
    local stop_perf,mark_perf
    if ctx.expected_players==1 and arg.lua_mifa_perf=='yes' then
        stop_perf,mark_perf=require('mifa_perf_check').start(ctx)
    end
    local frames,frame_timer=0,nil
    if ctx.expected_players==1 and arg.lua_mifa_capture=='yes' then
        frame_timer=y3.timer.loop(.15,function()
            frames=frames+1
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('art_%s_f%05d'):format(ctx.run,frames),960,540)
            ctx.record('ART_FRAME',('frame=%d phase=%s'):format(frames,ctx.training.phase()))
        end)
    end
    local function capture(label)
        if arg.lua_mifa_capture~='yes' then return end
        y3.player.with_local(function(player)
            local file=('art_%s_p%d_%s'):format(ctx.run,player:get_id(),label)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
            ctx.record('ART_CAPTURE','label='..label..' file='..file..'.png')
        end)
    end
    require('mifa_native_scenario').start(ctx,'ART_TEST',1050,function(wait,await,check,owners)
        owners('camp_ready',function() return #ctx.roster()==ctx.expected_players and ctx.round_view.inspect().visible end)
        wait(30)
        capture('camp')
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'enter field')
        if ctx.expected_players==4 then
            require('mifa_action_check').run(ctx,wait,await,check)
            require('mifa_feedback_check').run(ctx,wait,await,check,owners)
            return
        end
        local h=ctx.combat.hero(1)
        local function offer(s,weights)
            local levels=ctx.combat.spell_stats(h).spell_levels
            for _,spell in ipairs({'SP_007','SP_013'}) do
                if (levels[spell] or 0)==0 then weights[spell]=250 end
            end
        end
        require('mifa_expedition_check').survey(ctx,wait,check,true,{speed=1,offer=offer})
        local equipped=#ctx.combat.spell_stats(h).slots
        require('mifa_boss_check').fight(ctx,wait,check)
        owners('victory_saved',function(id)
            local v=ctx.round_view.inspect()
            local s=ctx.training.state(id)
            return v.visible and v.phase=='result' and s.result and s.result.reason=='boss_defeated' and s.save_status=='saved'
        end)
        capture('result')
        check('three_spells_equipped',equipped==3)
        check('boss_warn_and_release',(counts.BOSS_WARN or 0)>0 and (counts.BOSS_FIRE or 0)>0)
        wait(30)
        if frame_timer then frame_timer:remove() end
        if stop_perf then stop_perf() end
    end)
    return function(kind)
        if mark_perf then mark_perf(kind) end
        counts[kind]=(counts[kind] or 0)+1
        if ctx.expected_players==1 and counts[kind]==1 and (kind=='SEAL_OPEN' or kind=='SEAL_BREAK' or kind=='BOSS_FIRE') then
            y3.timer.wait(.1,function() capture(kind:lower()) end)
        end
    end
end
return Check
