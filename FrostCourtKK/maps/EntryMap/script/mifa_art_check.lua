-- The solo campaign uses real-time play, ordinary movement and rendered reward buttons.
-- Edge cases run in a separate four-client match and cannot change the campaign.
local Check={}
function Check.start(ctx)
    local counts={}
    local fan_hits={}
    local present_ref
    if ctx.expected_players==4 then ctx.art_fan_hits=fan_hits end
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
        if arg.lua_mifa_party_choice_cards=='yes' then
            require('mifa_party_choice_cards_check').run(ctx,wait,await,check,owners,capture)
            return
        end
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
    return function(kind,detail)
        if ctx.expected_players==4 and arg.lua_mifa_capture=='yes' then
            -- This test-only color change timestamps presentation independently of fan layout.
            if kind=='ART_TEST_CASE' and detail:find('name=start pass=1',1,true) then
                y3.player.with_local(function(owner)
                    present_ref=y3.ui.get_ui(owner,'GameHUD'):create_child('Image')
                    present_ref:set_anchor(.5,.5)
                    present_ref:set_ui_size(28,36)
                    present_ref:set_absolute_pos(y3.ui.get_window_width()*.96,y3.ui.get_window_height()*.26)
                    present_ref:set_intercepts_operations(false)
                    present_ref:set_z_order(19)
                    present_ref:set_image(106329)
                    present_ref:set_image_color(35,70,245,255)
                end)
            elseif present_ref and kind=='ART_FAN_TIMING' and detail:find('group=1 ',1,true) then
                y3.player.with_local(function()
                    present_ref:set_image_color(22,245,160,255)
                    ctx.record('ART_PRESENT_REFERENCE','color=green qpc_ns='..tostring(python.debug_ns_timestamp()))
                end)
            elseif present_ref and (kind=='BOSS_FIRE' or kind=='ART_TEST_END') then
                y3.player.with_local(function()
                    present_ref:remove()
                    present_ref=nil
                    ctx.record('ART_PRESENT_REFERENCE','color=off qpc_ns='..tostring(python.debug_ns_timestamp()))
                end)
            end
        end
        -- Audio-only full-density runs keep the device clock without issuing GPU readbacks.
        if ctx.expected_players==4 and (arg.lua_mifa_capture=='yes' or arg.lua_mifa_art_full_density=='yes') and
            (kind=='FEEDBACK_AUDIO' or kind=='FEEDBACK_STOP' or kind=='FEEDBACK_CLEAR' or kind=='ART_AUDIO_STATE'
                or (arg.lua_mifa_rescue_odd=='yes' and kind=='FEEDBACK_TRACK_REQUEST')) then
            ctx.record('ART_AUDIO_CLOCK',('source_event=%s audio_qpc_ns=%s %s')
                :format(kind,tostring(python.debug_ns_timestamp()),detail or ''))
        end
        if arg.lua_mifa_tracking_warning=='yes' and (kind=='BOSS_WARN' or kind=='BOSS_FIRE') and
            (detail:find('stage=2 kind=tracking ',1,true) or
            (arg.lua_mifa_stage3_warning=='yes' and detail:find('stage=3 ',1,true))) then
            ctx.record('ART_TRACK_CLOCK',('source_event=%s time_ns=%s %s')
                :format(kind,tostring(python.debug_ns_timestamp()),detail))
        end
        if ctx.expected_players==4 and kind=='BOSS_SHOT_END' then
            local key=detail:match('key=(%S+)')
            local seat=detail:match('reason=hit hit=(%d+)')
            if key and seat then fan_hits[key]=tonumber(seat) end
        end
        if mark_perf then mark_perf(kind) end
        counts[kind]=(counts[kind] or 0)+1
        if ctx.expected_players==1 and counts[kind]==1 and (kind=='SEAL_OPEN' or kind=='SEAL_BREAK' or kind=='BOSS_FIRE') then
            y3.timer.wait(.1,function() capture(kind:lower()) end)
        end
    end
end
return Check
