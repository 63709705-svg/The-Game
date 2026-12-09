-- The same native camp, physical relic chests, card clicks and defeat/return for expedition scenarios.
local Relics=require 'mifa_relics'
return function(ctx,wait,await,owners,prefix,neutral_cards)
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local count,suite=ctx.expected_players,arg.lua_mifa_chest_check
    local function place(h,x,y)
        h.unit:stop()
        h.unit:set_point(ctx.point(x,y),false)
    end
    local function park()
        for seat=1,count do place(c.hero(seat),-900,seat*200) end
    end
    local function capture(tag,immediate)
        if arg.lua_mifa_capture=='yes' then
            if not immediate then wait(4) end
            y3.player.with_local(function(p)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('%s_%s_p%d_%s'):format(suite,ctx.run,p:get_id(),tag),1280,720)
            end)
            if not immediate then wait(4) end
        end
    end
    local function start(number,before_depart)
        owners('ready_'..number,function()local m=ctx.round_view.inspect().meta;return ctx.round()==number and m and m.status=='ready' end)
        owners('roles_'..number,function(seat)return ctx.role_selection.chosen(seat) or ctx.round_view.test_native_click('CH_001') end)
        await(ctx.role_selection.ready,90,'all roles');wait(5)
        if before_depart then before_depart() end
        owners('depart_'..number,function(seat)return seat~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,95,'expedition')
        ctx.enemies.set_spawning(false);ctx.enemies.set_ai(false);c.set_autocast(false)
        for _,e in ipairs(c.enemies()) do c.remove(e,prefix:lower()..'_field') end
        park()
    end
    local function spawn()
        for _,p in ipairs({{350,120},{500,-380},{-440,190},{100,-600},{550,480},{-600,520}}) do
            local e=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=10,stationary=true,fixture=true})
            if e then return e end
        end
        error('no legal ordinary enemy spawn')
    end
    local function choose(label,targets)
        local rewards={}
        for seat=1,count do rewards[seat]=g.choice_state(seat).reward_id end
        owners('panel_'..label,function(seat)
            local s,u=g.choice_state(seat),v.inspect()
            if not u.visible or u.reward_id~=s.reward_id or u.revision~=s.revision or u.visible_button_count~=#s.choices then return false end
            local ids={}
            for i,card in ipairs(s.choices) do
                if not u.buttons[i].visible or u.buttons[i].id~=card.id then return false end
                ids[i]=card.id
            end
            ctx.record(prefix..'_PANEL',('stage=%s seat=%d reward=%s cards=%s picked=%s'):format(label,seat,s.reward_id,table.concat(ids,','),targets[seat]))
            return true
        end)
        wait(4)
        local frame=0
        owners('take_'..label,function(seat)
            local s,u=g.choice_state(seat),v.inspect()
            if s.reward_id~=rewards[seat] then return true end
            if s.submitted then return s.selected==targets[seat] end
            frame=frame+1
            if u.reward_id==s.reward_id and u.revision==s.revision and (frame-1)%10==0 then
                for i,card in ipairs(s.choices) do if card.id==targets[seat] then v.test_native_click(i);break end end
            end
            return false
        end)
    end
    local function select_chest(stage,desired,extra)
        park()
        place(c.hero(1),0,0)
        if not extra and not ctx.chest.target() then ctx.seek_next_chest() end
        await(function()return ctx.chest.target()~=nil end,60,'physical '..stage..' chest')
        local b=ctx.chest.target()
        assert(b.source==(extra and 'extra' or 'natural'))
        local pools={}
        for seat=1,count do
            pools[seat]={}
            for _,id in ipairs(Relics.order) do
                if (not extra or id~='RL_016') and Relics.preview(c.hero(seat).build,id,count) then table.insert(pools[seat],id) end
            end
        end
        local previous=y3.math.get_random_seed()
        local chosen,seed
        for attempt=1,3000 do
            local trial=20261207+7919*attempt
            y3.game.set_random_seed(trial)
            local matches={}
            for seat=1,count do
                local hand={table.unpack(pools[seat])}
                while #hand>3 do table.remove(hand,GameAPI.get_random_int(1,#hand)) end
                for _,id in ipairs(hand) do
                    if id==desired[seat] or (not desired[seat] and neutral_cards[id]) then matches[seat]=id;break end
                end
            end
            local valid=true
            for seat=1,count do if not matches[seat] then valid=false;break end end
            if valid then chosen,seed=matches,trial;break end
        end
        y3.game.set_random_seed(assert(seed,'no natural chest seed for '..stage))
        ctx.record(prefix..'_CHEST',('stage=%s id=%s source=%s seed=%d'):format(stage,b.id,b.source,seed))
        place(c.hero(1),b.x,b.y+75)
        await(function()return ctx.chest.target()~=b end,40,'chest contact')
        y3.game.set_random_seed(previous)
        wait(5);choose(stage,chosen)
        for seat=1,count do assert(g.has_relic(seat,chosen[seat]),stage..' award') end
    end
    local function defeat_and_return()
        park()
        local e=spawn()
        place(e,0,-80)
        for seat=1,count do
            local h=c.hero(seat)
            place(h,0,0)
            for _=1,30 do if not c.alive(h) then break end;c.melee(e,h,2000,220) end
            assert(not c.alive(h),'normal defeat')
        end
        await(function()return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,230,'normal result')
        wait(5);owners('return',function(seat)return seat~=1 or ctx.round_view.test_native_click('return') end)
    end
    return {place=place,park=park,start=start,spawn=spawn,capture=capture,choose=choose,
        open=select_chest,defeat_and_return=defeat_and_return}
end
