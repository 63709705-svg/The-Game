-- Isolated four-seat presentation regression. All damage and awards use normal game systems.
local Check={}
local Build=require 'mifa_spell_build'
local function capture(ctx,label)
    if arg.lua_mifa_capture~='yes' then return end
    if arg.lua_mifa_tracking_warning=='yes' and not label:match('^track[23]_') then return end
    y3.player.with_local(function(p)
        local file=('art_%s_p%d_%s'):format(ctx.run,p:get_id(),label)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
        ctx.record('ART_CAPTURE',('label=%s seat=%d file=%s.png'):format(label,p:get_id(),file))
    end)
end
function Check.run(ctx,wait,await,check,owners)
    local c,f,g=ctx.combat,ctx.feedback,ctx.growth
    local heroes=c.heroes()
    assert(#heroes==4)
    c.set_autocast(false);ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false)
    for _,e in ipairs(c.enemies()) do c.remove(e,'art_fixture') end
    local function place(a,x,y)
        a.unit:stop();a.unit:set_point(ctx.point(x,y),false)
    end
    local function park()
        for _,h in ipairs(heroes) do place(h,-180,(h.id-2.5)*105);h.unit:set_facing(180,0) end
    end
    park()
    for _,h in ipairs(heroes) do
        h.unit:set_hp(h.unit:get_attr('最大生命'))
        for _,spell in ipairs({'SP_007','SP_013'}) do
            local goal=spell=='SP_013' and 7 or 1
            while c.spell_stats(h,spell).spell_level<goal do
                local ok,ch=c.apply_upgrade(h,spell);assert(ok)
                if spell=='SP_013' then g.on_spell_level(h.id,spell,ch.before,ch.after) end
            end
        end
        local option=h.id==1 and 'AU_007' or h.id==2 and 'AU_008' or h.id==3 and 'AU_009'
        if option then assert(c.apply_upgrade(h,option)) end
    end
    g.activate_pending()
    await(g.paused,25,'art real attunement')
    owners('art_four_choices_readable',function(id)
        local v=ctx.choice_view.inspect()
        return v.visible and v.kind=='attune' and v.visible_button_count==2 and v.hidden_panel_visible_buttons==0 and v.buttons[1].name~=''
    end)
    capture(ctx,'four_choices');wait(4)
    owners('art_native_choice',function(id)
        local desired=id%2==1 and 'EL_1' or 'EL_4'
        for i,b in ipairs(ctx.choice_view.inspect().buttons) do if b.id==desired then return ctx.choice_view.test_native_click(i) end end
        return false
    end)
    await(function()return not g.paused() end,110,'four native attunements')
    local function spawn(x,y)
        local a
        for _,p in ipairs({{630,-360},{-440,190},{550,-380},{720,130}}) do
            a=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=9000,fixture=true,stationary=true})
            if a then break end
        end
        assert(a,'art target')
        place(a,x,y);return a
    end
    local primary,nearby=spawn(330,0),spawn(22,42)
    local function wave(mode)
        f.set_density(mode)
        park();place(primary,330,0);place(nearby,22,42)
        local before1,before2=primary.unit:get_hp(),nearby.unit:get_hp()
        local zones={}
        for _,h in ipairs(heroes) do zones[#zones+1]=assert(c.cast_spell(h,'SP_013',primary)) end
        for _,h in ipairs(heroes) do assert(c.cast(h,primary));zones[#zones+1]=assert(c.cast_spell(h,'SP_007')) end
        wait(12);capture(ctx,'four_'..mode)
        local states=c.elements.state(primary)
        check('art_states_'..mode,#states.burns>0 and #states.slows>0)
        await(function()return #c.area.instances()==0 and #c.projectiles()==0 and c.pending_bursts()==0 end,140,'three spells complete')
        wait(50)
        local total1,total2=before1-primary.unit:get_hp(),before2-nearby.unit:get_hp()
        local hits,pulses=0,0
        for _,z in ipairs(zones) do hits=hits+z.hits;pulses=pulses+z.pulse end
        ctx.record('ART_SPELL_WAVE',('density=%s seats=4 primary=%d nearby=%d before1=%.3f after1=%.3f before2=%.3f after2=%.3f pulses=%d hits=%d radius=%.3f trigger=%.3f burns=%d slows=%d')
            :format(mode,primary.id,nearby.id,before1,primary.unit:get_hp(),before2,nearby.unit:get_hp(),pulses,hits,zones[1].radius,zones[5].trigger,#states.burns,#states.slows))
        return {total1,total2,hits,pulses,zones[1].radius,zones[5].trigger,#states.burns,#states.slows}
    end
    local full=wave('full');local low=wave('low')
    for i=1,#full do check('art_density_same_'..i,math.abs(full[i]-low[i])<.05,('full=%.3f low=%.3f'):format(full[i],low[i])) end
    owners('art_low_budget',function(id)
        local s=f.inspect()
        ctx.record('ART_MIX',('viewer=%d density=%s native=%d suppressed=%d hidden=%d peak=%d loops=%d badges=%d'):format(id,s.density,s.played,s.suppressed,s.hidden,s.peak_normal,s.loops,s.badges))
        return s.hidden>0 and s.suppressed>0 and s.peak_normal<=2 and s.peak_normal>0 and s.loops==0 and s.badges==4
    end)
    local p3=heroes[3]
    while c.spell_stats(p3,'SP_013').spell_level<14 do assert(c.apply_upgrade(p3,'SP_013')) end
    assert(Build.attune(p3.build,'SP_013',14,'EL_4'))
    local ash=assert(c.cast_spell(p3,'SP_013',primary))
    await(function()return c.elements.state(primary).last_knock~=nil end,25,'combo knock')
    check('art_combo_instance',ash.snapshot.recipe=='RX_04')
    capture(ctx,'frostash')
    await(function() return #c.area.instances()==0 end,60,'clear reaction')
    local stress_density=arg.lua_mifa_art_full_density=='yes' and 'full' or 'low'
    f.set_density(stress_density)
    for _,h in ipairs(heroes) do assert(c.cast_spell(h,'SP_013',primary)) end
    ctx.record('ART_AUDIO_STATE',('phase=before_down density=%s areas=%d'):format(f.inspect().density,#c.area.instances()))
    heroes[4].unit:kill_by(primary.unit)
    await(function() return heroes[4].ghost_unit~=nil end,16,'rescue ghost')
    local ghost=heroes[4].ghost_unit:get_point()
    for id=1,3 do place(heroes[id],ghost:get_x()-95,ghost:get_y()+(id-2)*55) end
    wait(18);capture(ctx,'rescue')
    await(function()
        local meter=ctx.rescue.state().targets[4]
        return meter and meter.progress>=48
    end,90,'last twelve rescue ticks')
    for id=1,3 do
        assert(c.cast_spell(heroes[id],'SP_013',primary))
        assert(c.cast(heroes[id],primary))
    end
    await(function() return c.alive(heroes[4]) and not heroes[4].ghost end,130,'rescue completed')
    assert(c.cast_spell(heroes[4],'SP_013',primary))
    ctx.record('ART_AUDIO_STATE',('phase=rescue_rejoined areas=%d shots=%d')
        :format(#c.area.instances(),#c.projectiles()))
    owners('art_heard_rescue',function()
        local s=f.inspect()
        return (s.by_kind.rescue_wait or 0)>0 and (s.by_kind.rescue_done or 0)>0
    end)
    -- Let the full 2.58 s rescue-complete sample play over the live spell tails.
    wait(60)
    ctx.seek_art_boss()
    await(function()return ctx.training.phase()=='boss' and ctx.boss.state().active end,100,'boss entry')
    local boss=ctx.boss.state().actor
    local bp=boss.unit:get_point()
    for id,h in ipairs(heroes) do place(h,bp:get_x()-440,bp:get_y()+(id-2.5)*100) end
    local function warn() return ctx.boss.state().attacks.pending_count>0 end
    for t=1,230 do
        if warn() then break end
        if t%15==1 then for _,h in ipairs(heroes) do c.cast_spell(h,'SP_013',boss);c.cast(h,boss) end end
        wait(1)
    end
    check('art_boss_danger_in_'..stress_density,warn() and f.inspect().density==stress_density)
    local danger=require 'mifa_art_fan_check'
    local heard_warning
    y3.player.with_local(function(player)
        local s=f.inspect()
        ctx.record('ART_PRIORITY',('viewer=%d boss=%d rescue=%d rescue_done=%d choice_open=%d confirm=%d cut=%d normal=%d loop=%d')
            :format(player:get_id(),s.by_kind.barrage or 0,s.by_kind.rescue_wait or 0,s.by_kind.rescue_done or 0,s.by_kind.choice_open or 0,s.by_kind.choice_confirm or 0,s.preempted,s.ordinary,s.loops))
        heard_warning=(s.by_kind.barrage or 0)>0 and s.preempted>0 and s.ordinary==0 and s.loops==0
    end)
    danger.run(ctx,wait,await,check,owners,capture)
    -- Acknowledge the cached first-warning sample after the timed screenshots and hits.
    owners('art_heard_warning_over_four',function()
        assert(heard_warning,'missing local first-warning audio')
        return true
    end)
    if arg.lua_mifa_tracking_warning=='yes' then
        require('mifa_art_tracking_check').run(ctx,wait,await,check,place,capture)
    end
    if arg.lua_mifa_rescue_odd=='yes' then
        require('mifa_art_rescue_check').pause(ctx,wait,await,check,owners,capture)
    end
    for _,h in ipairs(heroes) do assert(c.cast_spell(h,'SP_013',boss)) end
    owners('vortex_active_before_result',function()
        local mix=f.inspect()
        return mix.loops==1 and mix.demands>0
    end)
    wait(8)
    y3.player.with_local(function()
        local mix=f.inspect()
        ctx.record('ART_AUDIO_STATE',('phase=before_victory loops=%d demands=%d'):format(mix.loops,mix.demands))
    end)
    boss.unit:kill_by(heroes[1].unit)
    await(function() return ctx.training.phase()=='result' end,400,'art victory')
    owners('art_real_result',function(id)
        local s=f.inspect()
        return ctx.training.state(id).save_status=='saved' and (s.by_kind.result_win or 0)>0 and s.loops==0 and s.demands==0
    end)
    capture(ctx,'four_result');wait(5)
    owners('art_return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
    await(function()return ctx.training.phase()=='prepare' and ctx.round()>1 end,140,'art fresh camp')
    ctx.record('ART_AUDIO_STATE','phase=fresh_camp')
    if arg.lua_mifa_rescue_odd=='yes' then
        require('mifa_art_rescue_check').restart(ctx,wait,await,check,owners,capture)
    else
        wait(60)
    end
    owners('art_no_previous_audio',function()
        local s=f.inspect()
        return s.active==0 and s.loops==0 and s.demands==0 and #c.projectiles()==0 and #c.area.instances()==0
    end)
end
return Check
