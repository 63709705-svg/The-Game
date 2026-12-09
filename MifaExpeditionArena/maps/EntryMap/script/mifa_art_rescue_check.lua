-- Native evidence for a four-seat rescue during the phase-three paired warning.
local RescueCheck={}

function RescueCheck.frame(ctx,label,lock)
    local state=ctx.rescue.state()
    local t=assert(state.targets[3])
    local distances,helpers,casters={},{},{}
    for _,area in ipairs(ctx.combat.area.instances()) do
        if area.spell=='SP_013' then casters[area.source.id]=true end
    end
    local sources={}
    for id=1,4 do
        local h=ctx.combat.hero(id)
        local p=(h.ghost_unit or h.unit):get_point()
        local distance=math.sqrt((p:get_x()-t.x)^2+(p:get_y()-t.y)^2)
        distances[h.id]=('%.2f'):format(distance)
        if ctx.combat.alive(h) and distance<=state.radius then helpers[#helpers+1]=h.id end
        if casters[h.id] then sources[#sources+1]=h.id end
    end
    assert(#helpers==1 and helpers[1]==4 and t.helpers==1,'P4 must be the only rescuer')
    if ctx.tick()==lock.warned then assert(#sources==4,'missing precast vortex owner') end
    y3.player.with_local(function(p)
        local hud=assert(ctx.rescue_view.inspect().targets[3])
        local pixels={}
        for i=1,20 do
            local angle=2*math.pi*(i-1)/20
            local point=ctx.point(t.x+state.radius*math.cos(angle),t.y+state.radius*math.sin(angle))
            local pix=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(point.handle))
            pixels[i]=('%.3f,%.3f'):format(pix:get_x(),pix:get_y())
        end
        ctx.record('ART_RESCUE_FRAME',('label=%s viewer=%d group=%d locked=%d target=3 helper=4 progress=%d helpers=%d remaining=%d distances=%s sources=%s ring_segments=%d ring=%s text=%s')
            :format(label,p:get_id(),lock.group,lock.target_id,t.progress,t.helpers,state.remaining,
                table.concat(distances,','),table.concat(sources,','),hud.ring_segments,table.concat(pixels,'|'),hud.progress_text))
    end)
end

local function phase(ctx,name)
    y3.player.with_local(function(p)
        local mix,boss,view=ctx.feedback.inspect(),ctx.boss.state(),ctx.rescue_view.inspect()
        ctx.record('ART_AUDIO_STATE',('phase=%s seat=%d round=%d tick=%d warnings=%d boss_shots=%d areas=%d shots=%d rescue_rings=%d loops=%d demands=%d ordinary=%d active=%d')
            :format(name,p:get_id(),ctx.round(),ctx.tick(),boss.attacks.pending_count,boss.attacks.shot_count,
                #ctx.combat.area.instances(),#ctx.combat.projectiles(),next(view.targets) and 1 or 0,mix.loops,mix.demands,mix.ordinary,mix.active))
    end)
end

function RescueCheck.pause(ctx,wait,await,check,owners,capture)
    local b,c,g=ctx.boss,ctx.combat,ctx.growth
    await(function() return c.alive(c.hero(3)) and not c.hero(3).ghost end,25,'P4 completed the native rescue')
    check('paired_rescue_completed',ctx.rescue.state().remaining==0 and c.hero(3).life==2)
    for id=1,4 do
        local h=c.hero(id)
        local level=c.spell_stats(h,'SP_003').spell_level
        assert(level<7,'native attunement already used')
        for _=level+1,7 do
            local ok,change=c.apply_upgrade(h,'SP_003')
            assert(ok)
            g.on_spell_level(h.id,'SP_003',change.before,change.after)
        end
    end
    g.activate_pending()
    await(function() return g.paused() and b.state().attacks.paused end,15,'real choice freeze')
    local at=ctx.tick()
    local state=b.state().attacks
    assert(state.pending_count+state.shot_count>0,'freeze needs a live hazard')
    phase(ctx,'pause_start')
    wait(8)
    capture(ctx,'track3_pause')
    wait(72)
    phase(ctx,'pause_end')
    capture(ctx,'track3_pause_end')
    local now=b.state().attacks
    check('paired_pause_freezes_hazards',at==ctx.tick() and now.pending_count==state.pending_count and now.shot_count==state.shot_count)
    owners('paired_pause_quiet_and_choice',function()
        local mix,v=ctx.feedback.inspect(),ctx.choice_view.inspect()
        return mix.paused and mix.ordinary==0 and mix.loops==0 and v.visible and v.kind=='attune'
    end)
    owners('paired_resume_with_native_card',function() return ctx.choice_view.test_native_click(1) end)
    await(function() return not g.paused() and not b.state().attacks.paused end,90,'choice resumes')
    wait(22)
end

function RescueCheck.restart(ctx,wait,await,check,owners,capture)
    capture(ctx,'track3_camp')
    wait(78)
    phase(ctx,'camp_3s')
    owners('paired_start_second_round',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
    await(function() return ctx.training.phase()=='battle' and ctx.round()>1 end,120,'actual next round')
    ctx.combat.set_autocast(false)
    ctx.enemies.set_spawning(false)
    ctx.enemies.set_ai(false)
    phase(ctx,'reopened')
    wait(12)
    capture(ctx,'track3_reopened')
    wait(65)
    phase(ctx,'reopened_3s')
    local a=ctx.boss.state().attacks
    local s=ctx.rescue.state()
    check('paired_no_previous_hazards_or_rescue',not ctx.boss.state().active and a.pending_count==0 and a.shot_count==0
        and not next(s.targets) and not next(ctx.rescue_view.inspect().targets) and s.remaining==2 and #ctx.combat.area.instances()==0)
end
return RescueCheck
