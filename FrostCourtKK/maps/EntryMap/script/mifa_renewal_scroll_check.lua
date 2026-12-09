-- Choose all prerequisites from real natural boxes. No injected inventory or RNG.
local Check={}
local Relics=require 'mifa_relics'
local SCROLL='RL_016'
-- The historical renewal rooms run with this specific catalog injected in mifa_arena.
local reference_pool={'RL_004','RL_005','RL_014',SCROLL}
local function list(cards)
    local ids={}
    for i,card in ipairs(cards) do ids[i]=card.id end
    return table.concat(ids,',')
end
local function ordinary(cards)
    for _,card in ipairs(cards) do if card.id~=SCROLL then return card.id end end
end

function Check.start(ctx)
    local suite=arg.lua_mifa_chest_check
    local full=suite=='scrollempty'
    local prefix=suite:upper()
    return require('mifa_native_scenario').start(ctx,prefix,240,function(wait,await,check,owners)
        local g,v=ctx.growth,ctx.choice_view
        local function camp(label,button)
            owners(label,function(seat)return seat==2 or ctx.round_view.test_native_click(button) end)
            wait(5)
        end
        local function roles(n)
            owners('roles_'..n,function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
            await(ctx.role_selection.ready,100,'camp selections')
        end
        local function depart(n)
            camp('start_'..n,'start')
            await(function()return ctx.training.phase()=='battle' end,90,'enter expedition')
            ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false);ctx.combat.set_autocast(false)
            for _,a in ipairs(ctx.combat.enemies()) do ctx.combat.remove(a,'scroll_field') end
        end
        local function place(seat,x,y)
            local u=ctx.combat.hero(seat).unit
            u:stop();u:set_point(ctx.point(x,y),false)
        end
        local function natural(n)
            assert(not g.paused() and not ctx.chest.state().active)
            place(1,0,0);place(2,-360,430)
            ctx.seek_next_chest()
            await(function()return ctx.chest.state().active~=nil end,48,'natural chest')
            local b=ctx.chest.state().active
            assert(b.id=='ob014_'..n and b.source=='natural' and not b.parent_id)
            return b
        end
        local function open(b)
            place(1,b.x,b.y+75);place(2,b.x,b.y-75)
            await(function()return ctx.chest.target()~=b end,20,'open '..b.id)
            wait(4)
        end
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(4)
        end
        local function panel(stage,b,screenshot)
            owners('view_'..stage,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if not s.reward_id then
                    if s.submitted or s.chest_id~=b.id or #s.choices~=0 then return false end
                else
                    if s.kind~='relic' or s.chest_id~=b.id or s.chest_source~=b.source or s.parent_id~=b.parent_id
                        or not u.visible or u.reward_id~=s.reward_id or u.visible_button_count~=#s.choices then return false end
                    if b.source=='extra' and not u.subtitle:find('续铭额外匣',1,true) then return false end
                    for i,card in ipairs(s.choices) do
                        if u.buttons[i].id~=card.id or not u.buttons[i].visible then return false end
                    end
                end
                ctx.record('SCROLL_PANEL',('stage=%s player=%d chest=%s source=%s parent=%s reward=%s cards=%s')
                    :format(stage,seat,b.id,b.source,b.parent_id or 'none',s.reward_id or 'none',#s.choices>0 and list(s.choices) or 'none'))
                return true
            end)
            if screenshot then capture(stage) end
        end
        local function pick(label,targets)
            local starting={g.choice_state(1),g.choice_state(2)}
            local next_touch=0
            local frame=0
            wait(6)
            owners('pick_'..label,function(seat)
                frame=frame+1
                local s=g.choice_state(seat)
                if targets[seat]==false then return not s.reward_id end
                if s.reward_id~=starting[seat].reward_id then return true end
                if s.submitted then return s.selected==targets[seat] end
                if frame<next_touch then return false end
                local u=v.inspect()
                if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision or u.action_mode then return false end
                for i,card in ipairs(s.choices) do
                    if card.id==targets[seat] and u.buttons[i].visible and u.buttons[i].id==card.id then
                        v.test_native_click(i)
                        next_touch=frame+10
                        break
                    end
                end
                return false
            end)
            await(function()return not g.paused() end,90,'reward not confirmed '..label)
        end
        local function inventory(seat)
            local items={}
            for _,id in ipairs(Relics.order) do if g.has_relic(seat,id) then items[#items+1]=id end end
            return table.concat(items,',')
        end
        owners('profiles',function(seat)
            local m=ctx.round_view.inspect().meta
            return m and m.status=='ready' and m.balance==(seat==1 and 300 or 0)
        end)
        roles(1)
        camp('research','research')
        for n=1,4 do camp('study_'..n,'change_study') end
        camp('buy_banish','buy')
        owners('purchase',function(seat)
            local m=ctx.round_view.inspect().meta
            return m.status=='ready' and m.banish_rank==(seat==1 and 1 or 0) and m.balance==0
        end)
        camp('prepare','prepare');depart(1)
        local first=natural(1)
        open(first);panel('first',first)
        local banned=assert(ordinary(g.choice_state(1).choices))
        owners('banish_mode',function(seat)return seat==2 or v.test_native_click('banish') end)
        owners('banish_one',function(seat)
            if seat==2 then return true end
            if v.inspect().action_mode~='banish' then return false end
            for i,card in ipairs(g.choice_state(1).choices) do if card.id==banned then return v.test_native_click(i) end end
            return false
        end)
        await(function()return g.is_banished(1,'relic',banned) end,70,'box action')
        pick('ordinary_one',{assert(ordinary(g.choice_state(1).choices)),assert(ordinary(g.choice_state(2).choices))})
        if full then
            local second=natural(2)
            open(second);panel('second',second)
            pick('ordinary_two',{assert(ordinary(g.choice_state(1).choices)),assert(ordinary(g.choice_state(2).choices))})
        end
        local parent=natural(full and 3 or 2)
        open(parent);panel('parent',parent,true)
        local initial,witness={},{}
        for seat=1,2 do
            local eligible={}
            for _,id in ipairs(reference_pool) do
                if id~=SCROLL and not g.has_relic(seat,id) and not g.is_banished(seat,'relic',id) then eligible[#eligible+1]=id end
            end
            witness[seat]=eligible
            initial[seat]=g.choice_state(seat)
            ctx.record('SCROLL_BASELINE',('player=%d chest=%s owned=%s banned=%s eligible=%s count=%d')
                :format(seat,parent.id,inventory(seat),seat==1 and banned or 'none',#eligible>0 and table.concat(eligible,',') or 'none',#eligible))
            assert(#eligible==seat-(full and 1 or 0),'wrong personal bonus pool')
        end
        pick('renewals',{SCROLL,SCROLL})
        owners('confirmations',function(seat)
            local awarded
            for _,id in ipairs(witness[seat]) do
                if g.has_relic(seat,id) then assert(not awarded,'more than one bonus');awarded=id end
            end
            if (awarded~=nil)~=(#witness[seat]>0) then return false end
            local expected=awarded and ('已获续铭 · 补领'..Relics.cards[awarded].name) or '已获续铭 · 没有可补领的铭物'
            local u=v.inspect()
            if u.confirmation~=expected or not u.confirmation_visible then return false end
            ctx.record('SCROLL_NOTICE',('player=%d chest=%s reward=%s bonus=%s message=%s')
                :format(seat,parent.id,initial[seat].reward_id,awarded or 'none',expected:gsub(' ','_')))
            return true
        end)
        capture('bonus')
        owners('repeat_both',function()return v.test_repeat() end)
        wait(5)
        await(function()return ctx.chest.target()~=nil end,60,'physical extra chest')
        local extra=ctx.chest.target()
        check('single_extra',extra.id==parent.id..'_extra' and extra.source=='extra' and extra.parent_id==parent.id
            and #ctx.chest.state().boxes==1 and ctx.chest.state().pending==0)
        open(extra)
        if full then
            check('both_empty',not g.paused() and #g.queue(1)==0 and #g.queue(2)==0)
        else
            await(function()return g.choice_state(2).kind=='relic' end,30,'single-seat extra')
            panel('extra',extra,true)
            local p1,p2=g.choice_state(1),g.choice_state(2)
            check('partial_extra',not p1.reward_id and #p2.choices==1 and p2.choices[1].id~=SCROLL
                and not g.has_relic(2,p2.choices[1].id))
            pick('extra',{false,p2.choices[1].id})
        end
        for seat=1,2 do
            ctx.record('SCROLL_INVENTORY',('stage=resolved player=%d owned=%s banned=%s'):format(seat,inventory(seat),seat==1 and banned or 'none'))
            check('inventory_'..seat,g.has_relic(seat,SCROLL) and (seat==2 or not g.has_relic(1,banned)))
        end
        wait(12)
        check('no_chain',not ctx.chest.target() and ctx.chest.state().pending==0 and not g.paused())
        if full then
            assert(ctx.training.finish('loss'))
            await(function()return ctx.training.state(1).can_return end,220,'settle first match')
            owners('saved',function()local u=ctx.round_view.inspect();return u.visible and u.phase=='result' and u.save_status=='saved' end)
            wait(8);camp('return','return')
            await(function()return ctx.round()==2 and ctx.training.phase()=='prepare' end,100,'return to camp')
            wait(6);roles(2);depart(2)
            check('reset',inventory(1)=='' and inventory(2)=='' and not g.is_banished(1,'relic',banned)
                and ctx.chest.state().pending==0 and #ctx.chest.state().boxes==0)
            for seat=1,2 do
                local old=initial[seat]
                local ok,why=g.submit(seat,old.round,old.batch_id,old.reward_id,SCROLL,'ui',old.revision)
                check('old_round_'..seat,not ok and why=='wrong_round','reason='..tostring(why))
            end
            local fresh=natural(1)
            open(fresh);panel('fresh',fresh,true)
            check('fresh_pool',#g.choice_state(1).choices==3 and #g.choice_state(2).choices==3 and g.choice_state(1).banishes==1)
            pick('fresh_ordinary',{assert(ordinary(g.choice_state(1).choices)),assert(ordinary(g.choice_state(2).choices))})
            for n=2,3 do
                local b=natural(n)
                open(b);panel('fresh_'..n,b)
                pick('fresh_ordinary_'..n,{assert(ordinary(g.choice_state(1).choices)),assert(ordinary(g.choice_state(2).choices))})
            end
            local last=natural(4)
            open(last);panel('empty_parent',last,true)
            local receipts={}
            for seat=1,2 do
                local s=g.choice_state(seat)
                receipts[seat]=s.reward_id
                check('all_ordinary_'..seat,inventory(seat)=='RL_004,RL_005,RL_014' and #s.choices==1
                    and s.choices[1].id==SCROLL and s.banishes==(seat==1 and 1 or 0))
            end
            pick('all_empty_scrolls',{SCROLL,SCROLL})
            owners('all_empty_notices',function(seat)
                local u=v.inspect()
                if not u.confirmation_visible or u.confirmation~='已获续铭 · 没有可补领的铭物' then return false end
                ctx.record('SCROLL_NOTICE',('player=%d chest=%s reward=%s bonus=none message=%s')
                    :format(seat,last.id,receipts[seat],u.confirmation:gsub(' ','_')))
                return true
            end)
            capture('empty_bonus')
            owners('repeat_empty_scrolls',function()return v.test_repeat() end)
            wait(5)
            await(function()return ctx.chest.target()~=nil end,60,'extra from all-empty bonus pools')
            local final=ctx.chest.target()
            check('empty_generated_one_extra',final.id==last.id..'_extra' and final.parent_id==last.id
                and final.source=='extra' and #ctx.chest.state().boxes==1 and ctx.chest.state().pending==0)
            open(final)
            wait(12)
            for seat=1,2 do
                ctx.record('SCROLL_INVENTORY',('stage=all_empty player=%d owned=%s banned=none'):format(seat,inventory(seat)))
            end
            check('empty_extra_resumed',not g.paused() and #g.queue(1)==0 and #g.queue(2)==0
                and #ctx.chest.state().boxes==0 and ctx.chest.state().pending==0)
        end
        check('resumed',not g.paused() and not ctx.chest.target() and ctx.chest.state().pending==0)
    end)
end
return Check
