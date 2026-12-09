-- Expedition chest rewards are earned through each owner's native controls, using the production catalog.
local Suite={}
local function ids(cards)
    local result={}
    for _,card in ipairs(cards) do result[#result+1]=card.id end
    return table.concat(result,',')
end
local function ordinary(cards)
    for _,card in ipairs(cards) do
        if card.id~='RL_016' and card.id~='RL_017' then return card.id end
    end
end
function Suite.start(ctx)
    local suite=arg.lua_mifa_chest_check
    local single=suite=='stridesolo'
    return require('mifa_native_scenario').start(ctx,suite:upper(),240,function(wait,await,check,owners)
        local g,v=ctx.growth,ctx.choice_view
        local relics=require 'mifa_relics'
        local catalog=relics.order
        ctx.record('STRIDE_CATALOG','cards='..table.concat(catalog,','))
        local function capture(stage)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),stage),1280,720)
            end)
            wait(4)
        end
        local function place(seat,x,y)
            local u=ctx.combat.hero(seat).unit
            u:stop();u:set_point(ctx.point(x,y),false)
        end
        owners('ready',function()local m=ctx.round_view.inspect().meta;return m and m.status=='ready' end)
        owners('roles',function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,90,'both roles')
        wait(6)
        owners('depart',function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,90,'enter expedition')
        ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false);ctx.combat.set_autocast(false)
        for _,a in ipairs(ctx.combat.enemies()) do ctx.combat.remove(a,'stride_field') end
        local function natural(n)
            place(1,0,0)
            if not single then place(2,-500,450) end
            assert(not g.paused() and not ctx.chest.target())
            ctx.seek_next_chest()
            await(function()return ctx.chest.target()~=nil end,45,'natural field chest')
            local b=ctx.chest.target()
            assert(b.source=='natural' and b.id=='ob014_'..n)
            return b
        end
        local function open(b)
            place(1,b.x,b.y+75)
            await(function()return ctx.chest.target()~=b end,24,'real chest contact')
            wait(5)
        end
        local function panel(stage,b)
            owners('panel_'..stage,function(seat)
                local s,u=g.choice_state(seat),v.inspect()
                if s.kind~='relic' or s.chest_id~=b.id or s.chest_source~=b.source or not u.visible
                    or u.revision~=s.revision or u.reward_id~=s.reward_id or u.visible_button_count~=#s.choices then return false end
                for i,card in ipairs(s.choices) do
                    if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                end
                ctx.record('STRIDE_PANEL',('stage=%s player=%d chest=%s source=%s reward=%s cards=%s')
                    :format(stage,seat,b.id,b.source,s.reward_id,ids(s.choices)))
                return true
            end)
        end
        local function pick(stage,targets)
            local initial={}
            for seat=1,ctx.expected_players do initial[seat]=g.choice_state(seat).reward_id end
            wait(6)
            local frame,again=0,0
            owners('pick_'..stage,function(seat)
                frame=frame+1
                local s,u=g.choice_state(seat),v.inspect()
                if s.reward_id~=initial[seat] then return true end
                if s.submitted then return s.selected==targets[seat] end
                if frame<again or u.reward_id~=s.reward_id or u.revision~=s.revision then return false end
                for i,card in ipairs(s.choices) do
                    if card.id==targets[seat] and u.buttons[i].visible and u.buttons[i].id==card.id then
                        v.test_native_click(i);again=frame+10;break
                    end
                end
                return false
            end)
            await(function()return not g.paused() end,60,'chest selection confirmed')
        end
        if single then
            local solo_count=0
            for _,id in ipairs(catalog) do if relics.party_eligible(id,1) then solo_count=solo_count+1 end end
            local prerequisite_count=math.min(3,solo_count-3)
            for n=1,prerequisite_count do
                local b=natural(n)
                open(b);panel('ordinary_'..n,b)
                if n==1 then capture('natural') end
                pick('ordinary_'..n,{assert(ordinary(g.choice_state(1).choices))})
            end
            local b=natural(prerequisite_count+1)
            local previous=y3.math.get_random_seed()
            y3.game.set_random_seed(require('mifa_relic_offer_seed').for_owner(ctx,1,'RL_016'))
            open(b)
            y3.game.set_random_seed(previous)
            panel('parent',b)
            pick('scroll',{'RL_016'})
            owners('bonus_notice',function()
                local u=v.inspect()
                if not u.confirmation_visible or not u.confirmation:find('已获续铭 · 补领',1,true) then return false end
                ctx.record('STRIDE_BONUS_NOTICE','message='..u.confirmation:gsub(' ','_'))
                return true
            end)
            capture('scroll')
            await(function()return ctx.chest.target()~=nil end,60,'real extra chest')
            local extra=ctx.chest.target()
            assert(extra.source=='extra' and extra.parent_id==b.id)
            open(extra);panel('extra',extra);capture('extra')
            local left=g.choice_state(1).choices
            local still_eligible={}
            local eligible_count=0
            for _,id in ipairs(catalog) do
                if relics.party_eligible(id,1) and id~='RL_016' and not g.has_relic(1,id) then
                    still_eligible[id]=true
                    eligible_count=eligible_count+1
                end
            end
            for _,card in ipairs(left) do
                assert(still_eligible[card.id]);still_eligible[card.id]=nil
            end
            check('eligible_extra_options',#left>0 and #left==math.min(3,eligible_count))
            pick('extra',{left[1].id})
            if prerequisite_count+1<4 then open(natural(prerequisite_count+2)) end
            local acquired=0
            for _,id in ipairs(catalog) do
                if g.has_relic(1,id) then assert(relics.party_eligible(id,1));acquired=acquired+1 end
            end
            check('queue_resumed',not g.paused() and #g.queue(1)==0)
            check('total_acquired',acquired==math.min(6,solo_count))
            return
        end
        local b=natural(1)
        local saved=y3.math.get_random_seed()
        local seeds=require 'mifa_relic_offer_seed'
        local selected
        for i=1,1024 do
            local trial=20261206+7919*i
            y3.game.set_random_seed(trial)
            if seeds.for_owner(ctx,1,'RL_017')==trial and seeds.for_owner(ctx,2,'RL_014')==trial then selected=trial;break end
        end
        y3.game.set_random_seed(assert(selected,'no shared native seed for the two chosen relics'))
        open(b)
        y3.game.set_random_seed(saved)
        panel('ordinary_1',b);capture('item')
        pick('natural_1',{'RL_017','RL_014'})
        check('exclusive_owner',g.has_relic(1,'RL_017') and not g.has_relic(2,'RL_017'))
        require('mifa_stride_native_probe').run(ctx,wait,await,check,place,capture)
        require('mifa_stride_key_check').run(ctx,wait,await,check,owners,place)
    end)
end
return Suite
