-- All owners play the ordinary expedition deck. Only target placement and XP pacing are accelerated.
local Check={}
local function compact(v) return tostring(v):gsub('%s+','_') end

function Check.start(ctx)
    local c,g,v=ctx.combat,ctx.growth,ctx.choice_view
    local count=ctx.expected_players
    local range_owner=count==2 and 1 or 3
    local xp_owner=count==4 and 4 or 2
    local aim={
        [2]={'UG_006','UG_007','UG_008','UG_007'},
        [4]={'UG_001','UG_002','UG_003','UG_001'},
        [8]={'UG_004','UG_005','UG_004','UG_004'},
        [12]={'UG_010','UG_010','UG_010','UG_010'},
    }
    aim[12][range_owner],aim[12][xp_owner]='UG_011','UG_012'
    local receipts,received={},{}
    for id=1,count do received[id]={} end
    require('mifa_native_scenario').start(ctx,'COMMONPARTY',240,function(wait,await,check,owners)
        assert(count>=2 and count<=4 and not ctx.expanded_spells and ctx.expedition,'regular party expedition required')
        local function spawn(x,y,kind,hp)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
                local actor=ctx.enemies.spawn(p[1],p[2],{kind=kind or 'EN_001',hp=hp or 800,stationary=true,fixture=true})
                if actor then actor.unit:set_point(ctx.point(x,y),false);return actor end
            end
            error('cannot spawn test target at '..x..','..y)
        end
        local function choose(id,state)
            local wanted=state.kind=='level' and aim[state.level] and aim[state.level][id]
            if wanted then
                for slot,card in ipairs(state.choices) do if card.id==wanted then return slot,card end end
                error('ordinary card missing '..wanted..' from '..state.batch_id..' P'..id)
            end
            -- The two other starter spells share the intervening levels; none of the damage samples depend on their rank.
            local options=state.level%2==0 and {'SP_007','SP_013'} or {'SP_013','SP_007'}
            for _,opt in ipairs(options) do
                for slot,card in ipairs(state.choices) do if card.id==opt then return slot,card end end
            end
            for slot,card in ipairs(state.choices) do
                if card.id~='UG_006' and card.id~='UG_005' and card.id~='UG_011' and card.id~='UG_012'
                    and card.id~='UG_009' then return slot,card end
            end
            error('no neutral filler choice for P'..id..' '..state.batch_id)
        end
        local function pick_batch()
            local selected={}
            local active=g.choice_state(1)
            local batch,level=assert(active.batch_id),active.level
            for id=1,count do
                local state=g.choice_state(id)
                if state.reward_id then
                    local slot,card=choose(id,state)
                    selected[id]={slot=slot,card=card,reward=state.reward_id}
                end
            end
            owners('visible_'..batch,function(id)
                local sel=selected[id]
                if not sel then return true end
                local b=v.inspect().buttons[sel.slot]
                return b and b.visible and b.id==sel.card.id and b.caption and b.values and true
            end)
            wait(6)
            local capture=arg.lua_mifa_capture=='yes' and active.kind=='level' and (level==2 or level==8 or level==12)
            y3.player.with_local(function(p)
                local id=p:get_id()
                local sel=selected[id]
                if not sel then return end
                local b=v.inspect().buttons[sel.slot]
                ctx.record('COMMONPARTY_PANEL',('player=%d level=%d batch=%s reward=%s slot=%d option=%s title=%s values=%s')
                    :format(id,level,batch,sel.reward,sel.slot,sel.card.id,compact(b.caption),compact(b.values)))
                if capture then
                    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('commonparty_%s_p%d_L%d'):format(ctx.run,id,level),1280,720)
                end
            end)
            if capture then wait(25) end
            local since=0
            owners('picked_'..batch,function(id)
                local sel=selected[id]
                if not sel then return true end
                if receipts[sel.reward] then
                    assert(receipts[sel.reward]==sel.card.id,'mismatched owner receipt')
                    return true
                end
                since=since+1
                if (since-1)%15==0 then v.test_native_click(sel.slot) end
                return false
            end)
            for id=1,count do
                local sel=selected[id]
                if sel then
                    local card=sel.card
                    assert(receipts[sel.reward]==card.id,'confirmed selection missing for P'..id)
                    if card.delta then received[id][card.id]=(received[id][card.id] or 0)+card.delta end
                    ctx.record('COMMONPARTY_CARD',('player=%d level=%d batch=%s reward=%s slot=%d option=%s tier=%d delta=%g')
                        :format(id,level,batch,sel.reward,sel.slot,card.id,card.tier or 0,card.delta or 0))
                end
            end
            await(function() return g.choice_state(1).batch_id~=batch end,35,'unclosed '..batch)
        end
        local function drain()
            if not g.paused() then return end
            while g.paused() do pick_batch() end
            local frozen=ctx.tick()
            await(function() return ctx.tick()>frozen end,35,'battle did not resume')
        end
        owners('arrived',function()
            local menu=ctx.round_view.inspect()
            return #ctx.roster()==count and ctx.training.phase()=='prepare' and menu.visible and menu.meta and menu.meta.status=='ready' and true
        end)
        wait(6)
        local frame=0
        owners('all_chose_wenzhu',function(id)
            if ctx.role_selection.chosen(id) then return ctx.role_selection.get(id)=='CH_001' end
            frame=frame+1
            if (frame-1)%15==0 then ctx.round_view.test_native_click('CH_001') end
            return false
        end)
        frame=0
        await(function()
            if ctx.training.phase()=='battle' then return true end
            frame=frame+1
            if (frame-1)%12==0 then
                y3.player.with_local(function(p) if p:get_id()==1 then ctx.round_view.test_native_click('start') end end)
            end
            return false
        end,150,'host start')
        ctx.enemies.set_ai(false)
        ctx.enemies.set_spawning(false)
        c.set_autocast(false)
        for _,actor in ipairs(c.enemies()) do c.remove(actor,'party_setup') end
        for id=1,count do assert(ctx.role_selection.get(id)=='CH_001' and c.hero(id).unit:get_owner():get_id()==id) end
        local combat_probe=require('mifa_common_party_combat_probe').new(ctx,wait,await,spawn)
        local pickup_probe=require('mifa_common_party_pickup_probe').new(ctx,wait,await,spawn,drain)
        combat_probe.baseline()
        pickup_probe.baseline()
        assert(g.state().level==1,'baseline reached first reward unexpectedly')
        local function next_level()
            local state=g.state()
            local hero=c.hero(1)
            for id=1,count do
                local u=c.hero(id).unit
                u:stop()
                u:set_point(id==1 and ctx.point(0,0) or ctx.point(1200,500+120*id),false)
            end
            local needed=(state.threshold-state.xp)*100-state.xp_remainder
            local bonus=received[1].UG_012 or 0
            for i=1,math.ceil(needed/(6*(100+bonus))) do spawn(0,0,'EN_005',10).unit:kill_by(hero.unit) end
            await(g.paused,65,'shared pickups failed to reach level '..(state.level+1))
            drain()
            assert(g.state().level==state.level+1,'unexpected level jump')
        end
        while g.state().level<12 do
            next_level()
            local level=g.state().level
            if level==2 then combat_probe.damage(1,assert(received[1].UG_006)) end
            if level==8 then combat_probe.speed(2,assert(received[2].UG_005)) end
        end
        pickup_probe.after(range_owner,xp_owner,assert(received[range_owner].UG_011),assert(received[xp_owner].UG_012))
        check('all_seats',true,('damage_owner=1 speed_owner=2 range_owner=%d xp_owner=%d seats=%d'):format(range_owner,xp_owner,count))
    end)
    return function(event,detail)
        if event=='CHOICE_INPUT_SYNC' and detail:find('accepted=1',1,true) and detail:find('origin=ui',1,true) then
            local reward=assert(detail:match(' reward=(%S+)'))
            assert(not receipts[reward],'duplicate native receipt '..reward)
            receipts[reward]=assert(detail:match(' option=(%S+)'))
        end
    end
end
return Check
