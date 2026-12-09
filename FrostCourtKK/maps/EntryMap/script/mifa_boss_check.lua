-- Native campaigns use movement and rendered card buttons; edge fixtures run in separate matches.
local Check={}
local function screenshot(ctx,label,seat)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(p)
        local id=p:get_id()
        if seat and id~=seat then return end
        local file=('boss_%s_p%d_%s'):format(ctx.run,id,label)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
        ctx.record('BOSS_CAPTURE',('label=%s file=%s.png seat=%d'):format(label,file,id))
    end)
end
local function start(ctx,round,wait,await,owners)
    owners('prepare_'..round,function(id)
        local v=ctx.round_view.inspect()
        if ctx.round()~=round or #ctx.roster()~=ctx.expected_players or not v.visible or v.phase~='prepare' then return false end
        return true
    end)
    wait(round==1 and 40 or 8)
    screenshot(ctx,round==1 and 'prepare' or 'restart')
    wait(6)
    owners('start_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
    await(function() return ctx.training.phase()=='battle' end,100,'battle did not start')
end
local function result(ctx,round,wait,await,check,owners)
    await(function() return ctx.training.phase()=='result' end,500,'result not reached')
    wait(5)
    owners('saved_results_'..round,function(id)
        local s,v=ctx.training.state(id),ctx.round_view.inspect()
        local payout=s.result
        if not payout or not v.visible or s.save_status~='saved' or v.phase~='result' or v.save_status~='saved' then return false end
        ctx.record('BOSS_RESULT_VIEW',('seat=%d visible=1 outcome=%s reason=%s match=%s saved=%s reward=%d title=%s')
            :format(id,payout.outcome,payout.reason,v.match_id,v.save_status,payout.reward,v.title))
        screenshot(ctx,'result'..round,id)
        return payout.outcome=='win' and payout.reason=='boss_defeated' and v.title=='远征胜利'
    end)
    wait(8)
    owners('return_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
    await(function() return ctx.round()==round+1 and ctx.training.phase()=='prepare' end,120,'return to prepare')
    wait(4)
    owners('fresh_lobby_'..round,function(id)
        local v=ctx.round_view.inspect()
        if v.phase~='prepare' or not v.visible then return false end
        screenshot(ctx,'fresh'..round,id)
        return true
    end)
    check('fresh_build_'..round,ctx.tick()==0 and ctx.growth.state().level==1 and ctx.growth.state().total==0
        and not ctx.boss.state().active and #ctx.combat.projectiles()==0)
end
local function move_party(ctx,state,tick)
    local a=state.actor
    if not a or not ctx.combat.alive(a) then return end
    local bp=a.unit:get_point()
    local x,y=bp:get_x(),bp:get_y()
    local down
    if ctx.rescue.state().remaining>0 then
        for id=1,ctx.expected_players do
            local h=ctx.combat.hero(id)
            if h.ghost_unit then down=h.ghost_unit:get_point(); break end
        end
    end
    for id=1,ctx.expected_players do
        local h=ctx.combat.hero(id)
        if ctx.combat.alive(h) then
            local p=h.unit:get_point()
            if down then
                if p:get_distance_with(down)>90 then h.unit:move_to_pos(down) else h.unit:stop() end
            else
                -- Run around the caster while keeping the nearest spell target in range.
                local hx,hy=p:get_x()-x,p:get_y()-y
                local bearing=math.atan(hy,hx)
                local radius=620+id*54
                local angle=bearing+.35
                local dst=ctx.point(x+math.cos(angle)*radius,y+math.sin(angle)*radius)
                if h.unit:can_walk_to(p,dst) then h.unit:move_to_pos(dst) end
            end
        end
    end
end
function Check.fight(ctx,wait,check,visit)
    local control,frame=0,0
    local recorded={}
    local rolling=ctx.expected_players==1 and arg.lua_mifa_capture=='yes' and not ctx.meta_test and not ctx.art_test
        and not (visit and visit.skip_screenshots)
    if rolling then y3.game.set_game_speed(1) end
    local function once(label)
        if recorded[label] then return end
        recorded[label]=true
        if ctx.expected_players==1 and not (visit and visit.skip_screenshots) then screenshot(ctx,label,1) end
    end
    local function observe()
        control=control+1
        local phase=ctx.training.phase()
        local s=ctx.boss.state()
        local stage=s.phase or 0
        if rolling and control%4==0 then
            frame=frame+1
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('boss_%s_f%05d'):format(ctx.run,frame),960,540)
            ctx.record('BOSS_FRAME',('frame=%d control=%d battle=%d phase=%s stage=%d'):format(frame,control,ctx.tick(),phase,stage))
        elseif control%4==2 then
            if phase=='boss' and (stage or 0)>0 then
                if not recorded['stage'..stage] then once('stage'..stage)
                else
                    for _,warning in ipairs(s.attacks and s.attacks.warnings or {}) do once('warning_'..warning.kind) end
                end
            elseif phase=='confirm' then once('death') end
        end
        if phase=='boss' then
            if control%8==1 and not ctx.growth.paused() then move_party(ctx,s,ctx.tick()) end
            if control%20==1 then
                local h=ctx.combat.hero(1)
                local unit=h.ghost_unit or h.unit
                local p=unit:get_point()
                ctx.record('BOSS_PILOT',('stage=%d player=1 x=%.1f y=%.1f hp=%.1f boss_hp=%.1f'):format(stage,p:get_x(),p:get_y(),h.unit:get_hp(),s.hp))
            end
        end
    end
    while ctx.training.phase()~='result' do
        observe()
        assert(control<6000,'boss encounter exceeded five minutes')
        wait(1)
    end
    for _=1,16 do observe();wait(1) end
    local outcome=ctx.training.state(1).result.outcome
    check('campaign_result',outcome=='win' or (visit and visit.allow_defeat and outcome=='loss'))
end
local function handoff_fixture(ctx,round,wait,await,check,owners)
    local h=ctx.combat.hero(1)
    ctx.combat.set_autocast(false)
    ctx.seal.test_window(9598,9800)
    if round==1 then
        local need=ctx.growth.state().threshold
        for _=1,math.ceil(need/6) do
            local mob=assert(ctx.enemies.spawn(550,-380,{kind='EN_005',fixture=true,stationary=true}))
            mob.unit:set_point(h.unit:get_point(),false);mob.unit:kill_by(h.unit)
        end
        await(function()
            local drops=ctx.growth.orbs()
            return drops[1] and drops[1].flight_remaining==3
        end,10,'no_incoming_handoff_reward')
    end
    ctx.seek_handoff()
    await(function() return ctx.tick()==9598 and ctx.seal.state().phase=='active' end,6,'active carry-over seal')
    if round==1 then
        local need=ctx.growth.state().threshold
        local mob=assert(ctx.enemies.spawn(-440,190,{kind='EN_001',fixture=true,stationary=true}))
        ctx.record('BOSS_EDGE_SETUP',('actor=%d seals=%d drops=%d threshold=%d'):format(mob.id,ctx.seal.state().remaining,#ctx.growth.orbs(),need))
        await(function() return ctx.tick()==9600 and ctx.growth.paused() end,9,'pending level at handoff')
        check('old_field_and_guide_removed',#ctx.enemies.targets()==0 and not ctx.seal_view.inspect().visible and
            ctx.seal.state().phase~='active' and not ctx.boss.state().active)
        wait(10)
        check('reward_holds_entry',ctx.tick()==9600 and ctx.training.phase()=='battle' and not ctx.boss.state().active)
        owners('handoff_claim_once',function() return ctx.choice_view.test_native_click(1) end)
    end
    await(function() return ctx.training.phase()=='boss' end,60,'boss after rewards')
    check('edge_boss_'..round,ctx.boss.state().active and #ctx.growth.queue(1)==0 and #ctx.enemies.targets()==0)
end
function Check.start(ctx)
    if ctx.frost then return require('mifa_frost_campaign_check').start(ctx) end
    if arg.lua_mifa_natural_party=='yes' then
        assert(ctx.expected_players==4 and not ctx.boss_edges,'natural party requires four normal seats')
        if arg.lua_mifa_choice_visibility=='yes' then return require('mifa_choice_visibility_check').start(ctx) end
        return require('mifa_natural_party_check').start(ctx)
    end
    return require('mifa_native_scenario').start(ctx,'BOSS_TEST',1050,function(wait,await,check,owners)
        local kind=ctx.boss_edges and 'edges' or 'campaign'
        ctx.record('BOSS_TEST_RUN',('type=%s seats=%d'):format(kind,ctx.expected_players))
        start(ctx,1,wait,await,owners)
        if not ctx.boss_edges then
            require('mifa_expedition_check').survey(ctx,wait,check,true)
            Check.fight(ctx,wait,check)
            result(ctx,1,wait,await,check,owners)
            return
        end
        require('mifa_boss_attacks_view').probe(ctx,ctx.combat.hero(1).unit:get_point())
        handoff_fixture(ctx,1,wait,await,check,owners)
        require('mifa_boss_attack_check').run(ctx,wait,await,check)
        require('mifa_boss_core_check').lethal(ctx,wait,await,check)
        result(ctx,1,wait,await,check,owners)
        start(ctx,2,wait,await,owners)
        handoff_fixture(ctx,2,wait,await,check,owners)
        require('mifa_boss_core_check').run(ctx,wait,await,check)
        result(ctx,2,wait,await,check,owners)
    end)
end
return Check
