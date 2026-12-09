-- Opt-in instrumentation for the normal-speed solo art campaign.
local Check={}

local function display(ctx)
    local fields={}
    for _,name in ipairs({'get_window_mode','get_game_x_resolution','get_game_y_resolution',
        'get_window_real_x_size','get_window_real_y_size','get_screen_x_resolution','get_screen_y_resolution'}) do
        local ok,value=pcall(function() return GameAPI[name]() end)
        fields[#fields+1]=name..'='..(ok and tostring(value):gsub('%s+','_') or 'unavailable')
    end
    ctx.record('PERF_DISPLAY',table.concat(fields,' '))
end

function Check.start(ctx,measured_phase)
    local particles={}
    local hidden=ctx.frame_profile and arg.lua_mifa_hide_test_particles=='yes'
    if ctx.frame_profile then
        ctx.record('FRAME_VISIBILITY',('hide_new_project_particles=%d omit_boss_warning_hud=%d skip_warning_arrow=%d')
            :format(hidden and 1 or 0,arg.lua_mifa_hide_boss_warning_hud=='yes' and 1 or 0,
                    arg.lua_mifa_skip_boss_warning_arrow=='yes' and 1 or 0))
    end
    local create,remove=y3.particle.create,y3.particle.remove
    y3.particle.create=function(data)
        local effect=create(data)
        if effect then
            if hidden then effect:set_visible(false) end
            local handle=effect:get_handle()
            if handle then particles[handle]=true end
        end
        return effect
    end
    y3.particle.remove=function(effect)
        local removed,exists=remove(effect)
        if removed then particles[effect:get_handle()]=nil end
        return removed,exists
    end

    local function count_fx()
        local count=0
        for handle in pairs(particles) do
            -- Also retire particles whose native duration elapsed without a Lua remove.
            if GameAPI.sfx_is_exist(handle) then count=count+1 else particles[handle]=nil end
        end
        return count
    end
    local function clock()
        return ('wall_s=%d counter_ns=%s'):format(os.time(),tostring(python.debug_ns_timestamp()))
    end
    local ordinal,window=0,nil
    local function flush()
        if not window then return end
        ctx.record('PERF_OBJECTS',('phase=%s first=%d last=%d samples=%d first_tick=%d last_tick=%d enemies=%d projectiles=%d particles=%d hero_shots=%d spit_shots=%d boss_shots=%d areas=%d %s%s')
            :format(window.phase,window.first,window.last,window.last-window.first+1,window.tick,window.last_tick,
                window.enemies,window.shots,window.fx,window.hero,window.spit,window.boss,window.areas,clock(),
                measured_phase and (' shards=%d flying_shards=%d'):format(window.shards,window.flying) or ''))
        window=nil
    end
    local function sample()
        local phase=ctx.training.phase()
        local boss=phase=='boss' and ctx.boss.state() or nil
        if measured_phase then
            phase=measured_phase()
            if not phase then flush();return end
        elseif phase=='battle' then
            if ctx.growth.paused() then phase='choice'
            elseif ctx.seal.state().phase=='active' then phase='seal'
            else phase='field' end
        elseif boss then phase='boss'..boss.phase end
        ordinal=ordinal+1
        if window and phase~=window.phase then flush() end
        if not window then
            window={phase=phase,first=ordinal,tick=ctx.tick(),enemies=0,shots=0,fx=0,hero=0,spit=0,boss=0,areas=0,shards=0,flying=0}
        end
        local hero=#ctx.combat.projectiles()
        local _,spit=ctx.enemies.ranged_counts()
        local boss_shots=boss and boss.attacks.shot_count or 0
        window.last,window.last_tick=ordinal,ctx.tick()
        window.enemies=math.max(window.enemies,#ctx.enemies.targets()+(boss and boss.active and 1 or 0))
        window.shots=math.max(window.shots,hero+spit+boss_shots)
        window.fx=math.max(window.fx,count_fx())
        window.hero,window.spit=math.max(window.hero,hero),math.max(window.spit,spit)
        window.boss,window.areas=math.max(window.boss,boss_shots),math.max(window.areas,#ctx.area.instances())
        if measured_phase then
            local shards,flying=ctx.growth.orbs(),0
            for _,orb in ipairs(shards) do if orb.collector then flying=flying+1 end end
            window.shards,window.flying=math.max(window.shards,#shards),math.max(window.flying,flying)
        end
        if ordinal%20==0 then flush() end
    end
    display(ctx)
    ctx.record('PERF_START',clock())
    local timer=y3.timer.loop(.05,ctx.frame_profile and ctx.frame_profile.callback('counter',sample) or sample)
    local function stop()
        timer:remove()
        flush()
        display(ctx)
        ctx.record('PERF_END',('samples=%d %s'):format(ordinal,clock()))
        y3.particle.create,y3.particle.remove=create,remove
    end
    local marked={PACE_RUN=true,BOSS_SPAWN=true,BOSS_DEATH=true,ART_TEST_END=true}
    local function observe(kind)
        if marked[kind] then ctx.record('PERF_MARK','source='..kind..' '..clock()) end
    end
    return stop,observe
end
return Check
