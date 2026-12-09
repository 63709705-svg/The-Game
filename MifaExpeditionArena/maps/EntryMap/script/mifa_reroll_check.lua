local Check={}
local function offer(s)
    local cards={}
    for _,c in ipairs(s.choices) do cards[#cards+1]=c.id..':'..(c.tier or 0) end
    return table.concat(cards,',')
end

function Check.start(ctx)
    local growth,view=ctx.growth,ctx.choice_view
    local reasons={}
    local function observe(event,detail)
        if event=='CHOICE_REROLL_SYNC' then
            local why=detail:match('reason=(%w+[%w_]*)')
            reasons[why]=(reasons[why] or 0)+1
        end
    end
    require('mifa_native_scenario').start(ctx,'REROLL',140,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.account)
        owners('profiles',function(id)
            local m=ctx.round_view.inspect().meta
            return m and m.status=='ready' and m.balance==(id==1 and 250 or 0) and m.reroll_rank==0
        end)
        owners('roles',function(id)
            if ctx.role_selection.chosen(id) then return true end
            return ctx.round_view.test_native_click('CH_001')
        end)
        await(ctx.role_selection.ready,100,'roles not ready')
        local function camp(action,stage,p1only)
            owners(stage,function(id) return p1only and id==2 or ctx.round_view.test_native_click(action) end)
            wait(4)
        end
        camp('research','open_research')
        for i=1,3 do camp('change_study','study_'..i) end
        owners('study_cost',function(id)
            local m=ctx.round_view.inspect().meta
            return m.heading=='重择研' and m.buttons.buy.enabled==(id==1) and m.buttons.buy.visible
        end)
        camp('buy','buy_rank_one',true)
        owners('purchase_persisted',function(id)
            local m=ctx.round_view.inspect().meta
            return m.status=='ready' and m.balance==0 and m.reroll_rank==(id==1 and 1 or 0)
        end)
        camp('prepare','camp')
        camp('start','start',true)
        await(function() return ctx.training.phase()=='battle' end,100,'battle failed to start')
        ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        for _,actor in ipairs(ctx.combat.enemies()) do ctx.combat.remove(actor,'reroll_setup') end
        local hero=ctx.combat.hero(1)
        hero.unit:set_point(ctx.point(0,0),false)
        ctx.combat.hero(2).unit:set_point(ctx.point(1500,500),false)
        for i=1,math.ceil(growth.state().threshold/6) do
            local actor=assert(ctx.enemies.spawn(290+i*70,120,{kind='EN_005',hp=10,stationary=true,fixture=true}))
            actor.unit:set_point(ctx.point(20,0),false)
            actor.unit:kill_by(hero.unit)
        end
        await(growth.paused,100,'shared level two')
        local original={growth.choice_state(1),growth.choice_state(2)}
        local function capture(stage)
            owners('panels_'..stage,function(id)
                local s,v=growth.choice_state(id),view.inspect()
                local expected=s.rerolls==1 and '重抽 1 次' or '重抽次数不足'
                if not v.reroll_visible or v.revision~=s.revision or v.reroll_caption~=expected or #v.buttons~=3 then return false end
                for i,c in ipairs(s.choices) do
                    if not v.buttons[i].visible or v.buttons[i].id~=c.id then return false end
                end
                ctx.record('REROLL_PANEL',('seat=%d stage=%s remaining=%d revision=%d offer=%s')
                    :format(id,stage,s.rerolls,s.revision,offer(s)))
                if arg.lua_mifa_capture=='yes' then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('reroll_%s_p%d_%s'):format(ctx.run,id,stage),1280,720)
                end
                return true
            end)
        end
        check('depart_allowances',original[1].rerolls==1 and original[2].rerolls==0)
        capture('before');wait(4)
        owners('original_clicks',function(id)
            if not view.test_native_click('reroll') then return false end
            if id==1 then assert(view.test_native_click('reroll'),'second native click did not fire') end
            return true
        end)
        await(function() return reasons.rerolled==1 and reasons.insufficient==1 end,90,'reroll requests unaccounted')
        owners('replay',function(id) return id==2 or view.test_repeat() end)
        await(function() return reasons.stale_offer==1 end,100,'old roll request not rejected')
        local s1,s2=growth.choice_state(1),growth.choice_state(2)
        check('new_personal_offer',s1.rerolls==0 and s1.revision==original[1].revision+1 and offer(s1)~=offer(original[1])
            and s1.reward_id==original[1].reward_id and s1.remaining_ticks<=original[1].remaining_ticks)
        check('other_offer_intact',s2.rerolls==0 and s2.revision==original[2].revision and offer(s2)==offer(original[2]))
        capture('after');wait(4)
        owners('select_both',function() return view.test_native_click(1) end)
        await(function() return not growth.paused() end,90,'unspent personal offer could not be chosen')
        check('resumed',growth.state().level==2)
    end)
    return observe
end
return Check
