-- Both processes use the ordinary expedition controller and the same native archive key.
local Check={}
function Check.start(ctx)
    local second=ctx.meta_test=='second'
    local first_hit,offered
    local function observe(kind,detail)
        if not first_hit and kind=='DAMAGE_APPLIED' and detail:find('kind=spell source=1 ',1,true)
            and detail:find('spell=SP_003',1,true) and detail:find('relation=enemy',1,true) then
            first_hit=tonumber(detail:match('amount=([%d%.]+)'))
        end
    end
    require('mifa_native_scenario').start(ctx,'ACCOUNT_TEST',1000,function(wait,await,check,owners)
        local capture=require('mifa_account_capture_gate').new(ctx,wait)
        local function state() return ctx.account.snapshot(1).profile end
        local function click(name) owners('click_'..name,function() return ctx.round_view.test_native_click(name) end) end
        local function page(name,label)
            await(function()
                local m=ctx.round_view.inspect().meta
                return m and m.tab==name and m.status=='ready'
            end,160,'waiting for '..name)
            wait(7)
            capture(label)
            wait(4)
        end
        -- The native loading overlay can outlive the first few simulation frames.
        wait(100)
        if not second then
            await(function()
                local m=ctx.round_view.inspect().meta
                return m and m.status=='load_failed'
            end,180,'retryable initial read')
            check('failed_read_blocks_departure',not ctx.training.state(1).can_start and not state())
            capture('load_retry');wait(6);click('retry_profile')
        end
        await(function() return state()~=nil and ctx.round_view.inspect().meta~=nil end,180,'account load at entrance')
        page('prepare',second and 'reopened' or 'prepare')
        local opening=state()
        if second then
            check('fresh_process_reloads_previous_purchase',opening.rank==1 and opening.balance==60 and opening.hunt_unlocked
                and opening.last and opening.last.match_id==arg.lua_mifa_meta_profile:sub(2)..'.r1')
            ctx.record('ACCOUNT_REOPEN',('previous=%s balance=%d rank=%d hunt=%d'):format(opening.last.match_id,
                opening.balance,opening.rank,opening.hunt_unlocked and 1 or 0))
        else
            check('new_profile',opening.rank==0 and opening.balance==0 and not opening.hunt_unlocked)
            click('tasks');page('tasks','tasks')
            click('research');page('research','insufficient')
            check('insufficient_rejected',not ctx.round_view.test_native_click('buy') and not ctx.account.request(1,ctx.round(),'buy','empty',opening.revision))
            click('prepare');page('prepare','ready')
        end
        click('start')
        await(function() return ctx.training.phase()=='battle' end,140,'begin expedition')
        wait(5)
        local h=ctx.combat.hero(1)
        local stats=ctx.combat.spell_stats(h)
        local rank=second and 1 or 0
        local expected=second and 10.7 or 10
        check('opening_build',ctx.growth.state().level==1 and ctx.growth.state().total==0 and #stats.slots==1
            and stats.spell_level==1 and stats.hunt_rank==0 and stats.local_percent==0 and stats.permanent_rank==rank
            and math.abs(stats.damage-expected)<.001 and #stats.elements==0)
        check('battle_purchase_rejected',not ctx.account.request(1,ctx.round(),'buy','battle',opening.revision))
        capture(second and 'next_strength' or 'first_strength')
        local visit={}
        visit.offer=function(s,priority)
            if s.kind~='event' then return end
            local ids={}
            for _,card in ipairs(s.choices) do ids[#ids+1]=card.id end
            local pool=table.concat(ids,',')
            if not offered then
                offered=pool
                ctx.record('ACCOUNT_OFFER',('pool=%s balance=%d unlocked=%d pending_seal=%d')
                    :format(pool,state().balance,state().hunt_unlocked and 1 or 0,ctx.account.snapshot(1).seal_success and 1 or 0))
                if arg.lua_mifa_capture=='yes' then
                    y3.game.set_game_speed(1)
                    capture(second and 'open_offer' or 'locked_offer')
                    y3.game.set_game_speed(4)
                end
            end
            if second then priority.AU_009=200 end
        end
        if second then visit.done=function() return ctx.combat.spell_stats(h).hunt_rank==1 end end
        require('mifa_expedition_check').survey(ctx,wait,check,true,visit)
        check('native_first_hit',first_hit and math.abs(first_hit-expected)<.03,'actual='..tostring(first_hit))
        check('event_pool',offered==(second and 'AU_007,AU_008,AU_009' or 'AU_007,AU_008'),'options='..tostring(offered))
        if second then
            check('new_imprint_selected',ctx.combat.spell_stats(h).hunt_rank==1 and state().rank==1 and state().balance==60)
            wait(16)
            if arg.lua_mifa_capture=='yes' then
                y3.game.set_game_speed(1)
                capture('hunt_selected')
                y3.game.set_game_speed(4)
            end
            wait(8)
            return
        end
        check('seal_waits_for_settlement',ctx.account.snapshot(1).seal_success and state().balance==0 and not state().hunt_unlocked)
        require('mifa_boss_check').fight(ctx,wait,check)
        y3.game.set_game_speed(1)
        await(function() return ctx.training.phase()=='result' and ctx.training.state(1).save_status=='saved' end,200,'reward committed')
        local settled=state()
        local result=ctx.training.state(1).result
        check('credited_once',settled.balance==160 and settled.hunt_unlocked and settled.quest_progress==1
            and settled.last.match_id==result.match_id and settled.last.base==100 and settled.last.bonus==60)
        wait(11);capture('result');wait(6)
        local success,status=ctx.account.settle(1,result)
        check('duplicate_settlement',success and status=='already_present' and state().balance==160 and state().quest_progress==1)
        click('return')
        await(function() return ctx.round()==2 and ctx.training.phase()=='prepare' and state() and state().balance==160 end,180,'return and reload')
        page('prepare','returned')
        click('tasks');page('tasks','unlocked')
        click('research');page('research','ranking')
        local previous=state().revision
        click('buy')
        await(function()
            local m=ctx.round_view.inspect().meta
            return m and m.status=='purchase_failed'
        end,160,'purchase upload retry')
        check('failed_upload_blocks_departure',not ctx.training.state(1).can_start and state().balance==160 and state().rank==0)
        capture('purchase_retry');wait(6);click('retry_profile')
        await(function() return state().rank==1 and state().balance==60 end,150,'first rank purchase')
        check('double_purchase_rejected',not ctx.account.request(1,ctx.round(),'buy','duplicate',previous) and state().balance==60)
        page('research','bought')
        ctx.record('ACCOUNT_HANDOFF',('balance=%d rank=%d hunt=%d match=%s'):format(state().balance,state().rank,state().hunt_unlocked and 1 or 0,result.match_id))
    end)
    return observe
end
return Check
