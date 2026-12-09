-- Independent native rooms for ordinary/EV_002 banishing and fixed-card redraws.
local Check={}
local function index(cards,id)
    for i,c in ipairs(cards) do if c.id==id then return i,c end end
end
local function signature(cards)
    local out={}
    for _,c in ipairs(cards) do out[#out+1]=c.id..':'..(c.tier or 0) end
    return table.concat(out,',')
end
function Check.start(ctx)
    local action=arg.lua_mifa_card_action
    local prefix=action:upper()
    assert(action=='banish' or action=='pin')
    local sync={}
    local function observe(event,detail)
        if event=='CHOICE_CARD_ACTION_SYNC' or event=='CHOICE_REROLL_SYNC' or event=='CHOICE_INPUT_SYNC' then
            local reason=detail:match('reason=([%w_]+)')
            if reason then sync[reason]=(sync[reason] or 0)+1 end
        end
    end
    require('mifa_native_scenario').start(ctx,prefix,340,function(wait,await,check,owners)
        local g,c,v=ctx.growth,ctx.combat,ctx.choice_view
        local function camp(label,button,who)
            owners(label,function(id) return who and who~=id or ctx.round_view.test_native_click(button) end)
            wait(5)
        end
        local function roles(round)
            owners('roles_'..round,function(id)
                return ctx.role_selection.chosen(id) or ctx.round_view.test_native_click('CH_001')
            end)
            await(ctx.role_selection.ready,100,'roles')
        end
        local function depart(round)
            camp('depart_'..round,'start',1)
            await(function()return ctx.training.phase()=='battle' end,120,'battle')
            ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false);c.set_autocast(false)
            for _,mob in ipairs(c.enemies()) do c.remove(mob,'card_action_setup') end
            c.hero(1).unit:set_point(ctx.point(0,0),false)
            c.hero(2).unit:set_point(ctx.point(1200,500),false)
        end
        local function panel(stage)
            owners('panel_'..stage,function(id)
                local s,u=g.choice_state(id),v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision or u.visible_button_count~=#s.choices then return false end
                for i,card in ipairs(s.choices) do
                    local b=u.buttons[i]
                    if not b or not b.visible or b.id~=card.id or (b.pinned==true)~=(card.pinned==true) then return false end
                end
                ctx.record(prefix..'_PANEL',('stage=%s seat=%d kind=%s batch=%s reward=%s revision=%d offer=%s banishes=%s pins=%s rerolls=%s pinned=%s')
                    :format(stage,id,s.kind,s.batch_id,s.reward_id,s.revision,signature(s.choices),tostring(s.banishes),
                        tostring(s.pins),tostring(s.rerolls),s.pinned or 'none'))
                if arg.lua_mifa_capture=='yes' then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(action,ctx.run,id,stage),1280,720)
                end
                return true
            end)
            wait(5)
        end
        local function click_for_action(label,id)
            owners('mode_'..label,function()return v.test_native_click(action) end)
            owners('target_'..label,function(seat)
                local s=g.choice_state(seat)
                local slot=index(s.choices,id)
                return slot~=nil and v.inspect().action_mode==action and v.test_native_click(slot)
            end)
            await(function()return (sync[action=='banish' and 'banished' or 'pinned'] or 0)==1 and (sync.insufficient or 0)>=1 end,
                100,'missing owner or zero-balance action')
            wait(4)
        end
        local function earn(level)
            local st=g.state()
            assert(st.level==level-1)
            local hero=c.hero(1)
            hero.unit:set_point(ctx.point(0,0),false)
            for i=1,math.ceil((st.threshold-st.xp)/6) do
                local mob
                for _,p in ipairs({{350,0},{540,-350},{-440,190},{150,-600},{550,480}}) do
                    mob=ctx.enemies.spawn(p[1],p[2],{kind='EN_005',hp=10,fixture=true,stationary=true})
                    if mob then break end
                end
                assert(mob,'XP enemy')
                mob.unit:set_point(hero.unit:get_point(),false)
                mob.unit:kill_by(hero.unit)
            end
            await(function() local s=g.choice_state(1);return s.kind=='level' and s.level==level end,120,'no level '..level)
            wait(5)
        end
        local function accept(label)
            -- XP, new-spell and attunement choices each use their own native reward button.
            local step=0
            while g.paused() do
                step=step+1
                assert(step<6,'too many pending rewards')
                wait(5)
                local a,b=g.choice_state(1),g.choice_state(2)
                local function outstanding(old,id)
                    local s=g.choice_state(id)
                    return old.reward_id and not old.submitted and old.reward_id==s.reward_id and not s.submitted
                end
                owners(label..'_'..step,function(id)
                    local s=g.choice_state(id)
                    if not s.reward_id or s.submitted then return true end
                    local slot=1
                    for i,card in ipairs(s.choices) do
                        if card.category=='generic' and card.id~='UG_012' then slot=i;break end
                        if card.category=='spell_level' then slot=i end
                    end
                    return v.test_native_click(slot)
                end)
                await(function()return not outstanding(a,1) and not outstanding(b,2) end,100,'award '..label)
            end
        end
        local function await_reason(label,reason,send)
            local old=sync[reason] or 0
            owners(label,function(id)return id==2 or send() end)
            await(function()return (sync[reason] or 0)==old+1 end,90,'receipt '..reason)
            wait(4)
        end
        owners('profiles',function(id)
            local m=ctx.round_view.inspect().meta
            return m and m.status=='ready' and m.balance==(id==1 and (action=='pin' and 550 or 300) or 0)
        end)
        roles(1)
        camp('research','research',1)
        for i=1,(action=='pin' and 5 or 4) do
            camp('study_'..i,'change_study',1)
            if i==3 and action=='pin' then camp('buy_reroll','buy',1) end
        end
        owners('study_cost',function(id)
            if id==2 then return true end
            local m=ctx.round_view.inspect().meta
            return m.heading==(action=='banish' and '弃择研' or '留择研') and m.buttons.buy.enabled==true
        end)
        camp('buy_action','buy',1)
        owners('purchase',function(id)
            local m=ctx.round_view.inspect().meta
            return m.status=='ready' and m.balance==0 and m[action..'_rank']==(id==1 and 1 or 0)
        end)
        camp('camp','prepare',1)
        depart(1)
        local wanted='UG_006'
        if action=='banish' then
            earn(2)
            local p1,p2=g.choice_state(1),g.choice_state(2)
            local target=assert(index(p1.choices,wanted))
            assert(p1.banishes==1 and p2.banishes==0 and target==index(p2.choices,wanted))
            click_for_action('strong_spell',wanted)
            await_reason('replay','stale_offer',v.test_repeat)
            local a,b=g.choice_state(1),g.choice_state(2)
            local kept={}
            for _,card in ipairs(p1.choices) do if card.id~=wanted then kept[#kept+1]=card end end
            check('personal_remove',signature(a.choices)==signature(kept) and a.banishes==0 and a.revision==p1.revision+1)
            check('other_unchanged',signature(b.choices)==signature(p2.choices) and b.revision==p2.revision and b.banishes==0)
            panel('removed')
            accept('level_2')
            for level=3,16 do
                earn(level)
                if level==16 then
                    local first,other=g.choice_state(1),g.choice_state(2)
                    check('later_level',not index(first.choices,wanted) and index(other.choices,wanted)~=nil,
                        ('owner=%s peer=%s'):format(signature(first.choices),signature(other.choices)))
                end
                accept('level_'..level)
            end
            -- A real exhausted imprint pool reaches the event's ordinary-card fallback.
            -- Grant both seats the same imprints through the production upgrade API.
            local Build=require 'mifa_spell_build'
            for id=1,2 do
                local hero=c.hero(id)
                local counts={}
                for _,key in ipairs(Build.imprints) do
                    local n=0
                    while c.apply_upgrade(hero,key) do n=n+1;assert(n<=12,'imprint cap') end
                    counts[#counts+1]=key..':'..n
                end
                ctx.record('BANISH_FIXTURE',('stage=exhaust_imprints seat=%d grants=%s'):format(id,table.concat(counts,',')))
            end
            ctx.seek_banish_seal()
            require('mifa_cardinal_check').break_active_seals(ctx,c.hero(1),await)
            await(function()return g.choice_state(1).kind=='event' end,100,'seal reward')
            local first,other=g.choice_state(1),g.choice_state(2)
            check('event_fallback',first.offer_kind=='generic' and other.offer_kind=='generic'
                and not index(first.choices,wanted) and index(other.choices,wanted)~=nil)
            panel('event')
            accept('event')
            assert(ctx.training.finish('loss'))
            await(function()return ctx.training.state(1).can_return end,220,'settlement')
            owners('saved_results',function()
                local u=ctx.round_view.inspect()
                return u.phase=='result' and u.visible and u.save_status=='saved'
            end)
            wait(8)
            camp('return','return',1)
            await(function()return ctx.training.phase()=='prepare' and ctx.round()==2 end,120,'return')
            wait(6)
            roles(2);depart(2);earn(2)
            local fresh,peer=g.choice_state(1),g.choice_state(2)
            check('reset',index(fresh.choices,wanted)~=nil and index(peer.choices,wanted)~=nil and fresh.banishes==1 and peer.banishes==0)
            panel('restarted')
            accept('restarted')
        else
            local hero=c.hero(1)
            assert(hero.build.reroll_allowance==1)
            hero.build.reroll_allowance=2
            ctx.record('PIN_FIXTURE','stage=extra_redraw seat=1 account=1 for_test=2')
            hero.build.banish_allowance=1
            ctx.record('PIN_FIXTURE','stage=earlier_slot_banish seat=1 account=0 for_test=1')
            for level=2,8 do earn(level);if level<8 then accept('level_'..level) end end
            local first,other=g.choice_state(1),g.choice_state(2)
            for i=#first.choices,2,-1 do
                local option=first.choices[i].id
                if option=='UG_004' or option=='UG_009' then wanted=option;break end
            end
            local slot,card=index(first.choices,wanted)
            assert(slot and slot>1 and first.pins==1 and first.rerolls==2 and other.pins==0)
            -- The peer uses any available card to exercise a zero-balance fixed-card request.
            owners('pin_mode',function()return v.test_native_click('pin') end)
            owners('pin_card',function(id)return v.inspect().action_mode=='pin' and v.test_native_click(id==1 and slot or 1) end)
            await(function()return sync.pinned==1 and sync.insufficient==1 end,100,'pin receipts')
            await_reason('replay','stale_offer',v.test_repeat)
            local function check_pin(stage,remaining)
                local s,p=g.choice_state(1),g.choice_state(2)
                local seen={}
                for _,candidate in ipairs(s.choices) do assert(not seen[candidate.id]);seen[candidate.id]=true end
                check(stage,s.pinned==wanted and s.choices[slot].pinned and s.choices[slot].id==wanted
                    and s.choices[slot].tier==card.tier and s.choices[slot].before==card.before and s.choices[slot].after==card.after
                    and s.pins==0 and s.rerolls==remaining and not p.pinned and p.revision==other.revision
                    and signature(p.choices)==signature(other.choices),
                    ('slot=%d option=%s tier=%d rerolls=%d offer=%s'):format(slot,wanted,card.tier,remaining,signature(s.choices)))
            end
            check_pin('pinned',2);panel('locked')
            local blocked=first.choices[1].id
            local start_x,start_y
            local function position(stage,expected_count)
                owners('position_'..stage,function(seat)
                    local s,u=g.choice_state(seat),v.inspect()
                    if not u.visible or u.revision~=s.revision or u.reward_id~=s.reward_id then return false end
                    if seat==2 then return s.revision==other.revision and signature(s.choices)==signature(other.choices) end
                    local i=index(s.choices,wanted)
                    local b=i and u.buttons[i]
                    if not (b and b.visible and b.id==wanted and b.pinned and b.slot==slot and s.pin_slot==slot
                        and u.visible_button_count==expected_count and s.choices[i].tier==card.tier) then return false end
                    if stage=='locked' then start_x,start_y=b.x,b.y end
                    if math.abs(b.x-start_x)>.1 or math.abs(b.y-start_y)>.1 then return false end
                    if stage~='locked' and index(s.choices,blocked) then return false end
                    ctx.record('PIN_POSITION',('stage=%s seat=1 slot=%d option=%s tier=%d x=%.3f y=%.3f count=%d blocked=%s remaining=%d')
                        :format(stage,slot,wanted,card.tier,b.x,b.y,expected_count,blocked,s.rerolls))
                    if stage=='shrunk' and arg.lua_mifa_capture=='yes' then
                        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('pin_%s_p1_shrunk'):format(ctx.run),1280,720)
                    end
                    return true
                end)
            end
            position('locked',3)
            owners('banish_earlier_mode',function(seat)return seat~=1 or v.test_native_click('banish') end)
            await_reason('banish_earlier_card','banished',function()
                return v.inspect().action_mode=='banish' and v.test_native_click(1)
            end)
            position('shrunk',2)
            for n=1,2 do
                await_reason('reroll_'..n,'rerolled',function()return v.test_native_click('reroll') end)
                check_pin('preserved_'..n,2-n)
                position('redraw'..n,3)
                if n==1 then await_reason('replay_redraw','stale_offer',v.test_repeat) end
            end
            panel('twice')
            -- Reach the selected card's real soft cap while its reward is still open.
            local n=0
            while c.apply_upgrade(hero,wanted,card.tier) do n=n+1;assert(n<=30,'cap not reached') end
            assert(n>0 and not c.preview_upgrade(hero,wanted,card.tier))
            ctx.record('PIN_FIXTURE',('stage=reach_soft_cap seat=1 option=%s tier=%d grants=%d'):format(wanted,card.tier,n))
            await(function()return not g.choice_state(1).pinned end,90,'ineligible pin did not release')
            local released,peer=g.choice_state(1),g.choice_state(2)
            check('ineligible_released',not released.pinned and not index(released.choices,wanted) and #released.choices>0
                and released.pins==0 and released.rerolls==0 and signature(peer.choices)==signature(other.choices))
            panel('released')
            accept('after_release')
        end
        check('both_finished',not g.paused())
    end)
    return observe
end
return Check
