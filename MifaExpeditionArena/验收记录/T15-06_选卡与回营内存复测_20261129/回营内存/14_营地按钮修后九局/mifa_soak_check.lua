-- One real-time game process, alternating ordinary expeditions, native saves and camp.
local Check={}
local SECOND=1000000000
local DURATION=1800*SECOND
local CYCLE=210*SECOND

local function clock()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))),'invalid host counter')
end

local function measure(ctx)
    local s=ctx.restart_watch.measure()
    s.counter_ns=clock()
    s.phase=ctx.training.phase()
    if s.phase=='battle' then
        if ctx.growth.paused() then s.phase='choice'
        elseif ctx.seal.state().phase=='active' then s.phase='seal'
        else s.phase='field' end
    end
    s.heroes,s.enemies=#ctx.combat.heroes(),#ctx.combat.enemies()
    s.hero_shots,s.bursts=#ctx.combat.projectiles(),ctx.combat.pending_bursts()
    s.warnings,s.spit_shots=ctx.enemies.ranged_counts()
    s.projectiles=s.hero_shots+s.spit_shots
    s.orbs,s.choice=#ctx.growth.orbs(),ctx.choice_view.inspect().visible and 1 or 0
    s.areas,s.area_fx=#ctx.area.instances(),ctx.area.fx_count()
    local audio=ctx.feedback.inspect()
    s.audio,s.loops,s.demands=audio.active,audio.loops,audio.demands
    return s
end

local fields={'counter_ns','phase','heroes','enemies','projectiles','hero_shots','spit_shots','warnings','bursts','orbs',
    'choice','areas','area_fx','particles','tracked_units','old_units','old_particles','timers','ctimers','ltimers',
    'timer_ids','ctimer_ids','ltimer_ids','round_timers','old_timers','stale_callbacks','audio','loops','demands'}

local function emit(ctx,event,s,extra)
    local list={}
    for _,key in ipairs(fields) do list[#list+1]=key..'='..tostring(s[key]) end
    if extra then list[#list+1]=extra end
    ctx.record(event,table.concat(list,' '))
end

local function clean(s,heroes)
    return s.heroes==heroes and s.tracked_units==heroes and s.enemies+s.projectiles+s.orbs+s.bursts+s.warnings+
        s.areas+s.area_fx+s.choice+s.particles+s.old_units+s.old_particles+s.old_timers+s.round_timers+
        s.stale_callbacks+s.loops+s.demands==0
end

local function capture(ctx,label)
    if arg.lua_mifa_capture~='yes' then return end
    local file='soak30_'..ctx.run..'_'..label
    GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
    ctx.record('SOAK30_CAPTURE',('label=%s file=%s.png counter_ns=%d'):format(label,file,clock()))
end

local function end_battle(ctx,hero)
    local point=hero.unit:get_point()
    local attacker
    -- Reuse one ordinary live monster if possible. A fixture only fills an empty arena.
    for _,mob in ipairs(ctx.combat.enemies()) do
        if ctx.combat.alive(mob) then attacker=mob;break end
    end
    if not attacker then
        for _,xy in ipairs({{point:get_x(),point:get_y()},{720,0},{500,-380},{-440,190},{100,-600},{550,480}}) do
            attacker=ctx.enemies.spawn(xy[1],xy[2],{kind='EN_001',fixture=true,stationary=true})
            if attacker then break end
        end
    end
    assert(attacker,'no expedition attacker for end of cycle')
    attacker.unit:set_point(point,false)
    local ok,reason=ctx.combat.melee(attacker,hero,hero.unit:get_hp()+1000,320)
    if not ok then
        -- A native collision correction can leave the pair on opposite sides of a rock.
        -- Credit the existing attacker through the engine death event in that case.
        assert(reason=='blocked' or reason=='range',reason)
        hero.unit:kill_by(attacker.unit)
    end
    ctx.record('SOAK30_CYCLE_DEFEAT',('method=%s source=%d counter_ns=%d'):format(ok and 'melee' or 'native_kill',attacker.id,clock()))
end

function Check.start(ctx)
    local begin,last,previous_phase,pulse,capture_open,capture_mid
    local count,cycles=0,0
    local memory
    local camp_memory=arg.lua_mifa_camp_memory=='yes'
    local single_heap=camp_memory and arg.lua_mifa_natural_heap_window=='yes'
    local full=arg.lua_mifa_full_expeditions=='yes' or camp_memory
    local minimum_rounds=single_heap and 1 or camp_memory and 9 or 4
    local field_open=false
    local field_ticks,late_ticks=0,0
    if full and not camp_memory then assert(arg.lua_mifa_memory_diag=='yes' and arg.lua_mifa_capture=='yes') end
    local max_enemies,max_projectiles,max_particles=0,0,0
    local activations={SP_003=0,SP_007=0,SP_013=0,choices=0}
    local time_limit=single_heap and 1200 or camp_memory and 9000 or full and 3700 or 2260
    require('mifa_native_scenario').start(ctx,'SOAK30',time_limit,function(wait,await,check,owners)
        local function state() return ctx.training.state(1) end
        local function profile() return ctx.account.snapshot(1).profile end
        local function click(action)
            owners('click_'..action,function() return ctx.round_view.test_native_click(action) end)
        end
        local function baseline(stage,heroes)
            local s
            await(function() s=measure(ctx);return clean(s,heroes) end,240,'uncleared expedition '..stage)
            emit(ctx,'SOAK30_CLEAN',s,('stage=%s match=%s balance=%d revision=%d')
                :format(stage,state().match_id,profile().balance,profile().revision))
            if memory then memory.baseline(wait,stage,cycles) end
            if camp_memory and stage=='prepare' then
                collectgarbage('collect')
                local start=clock()
                ctx.record('CAMP_MEMORY_BEGIN',('cycle=%d phase=%s counter_ns=%d lua_kib=%.3f'):format(cycles,s.phase,start,collectgarbage('count')))
                repeat wait(1) until clock()-start>=10*SECOND
                local finished=measure(ctx)
                assert(finished.phase=='prepare' and clean(finished,1),'camp changed during memory sample')
                emit(ctx,'CAMP_MEMORY_END',finished,('cycle=%d balance=%d revision=%d'):format(cycles,profile().balance,profile().revision))
            end
        end
        wait(100)
        await(function()return state().can_start end,140,'initial account preparation')
        check('fresh_isolated_profile',#ctx.roster()==1 and state().expedition and profile().balance==0 and profile().revision==0)
        y3.game.set_game_speed(1)
        if arg.lua_mifa_memory_diag=='yes' then memory=require('mifa_soak_memory').new(ctx,clock) end
        local function load_elapsed(now) return now-begin-(memory and memory.overhead or 0) end
        if full and arg.lua_mifa_comparison_seed then
            local seed=assert(math.tointeger(tonumber(arg.lua_mifa_comparison_seed)))
            y3.game.set_random_seed(seed)
            assert(y3.math.get_random_seed()==seed,'comparison RNG seed mismatch')
            ctx.record('SOAK30_COMPARISON',('seed=%d enemy_models=%s shard_labels=%s')
                :format(seed,arg.lua_mifa_legacy_enemy_models=='yes' and 'swap' or 'direct',
                    arg.lua_mifa_legacy_shard_labels=='yes' and 'create' or 'reuse'))
        end
        begin=clock()
        local field_goal=single_heap and 9600 or 36000
        local schedule=full and ('profile=full_expeditions minimum_rounds=%d required_field_ticks=%d required_late_ticks=2400'):format(minimum_rounds,field_goal) or 'cycle_ns='..CYCLE
        ctx.record('SOAK30_BEGIN',('counter_ns=%d target_ns=%d %s speed=1'):format(begin,DURATION,schedule))
        local peak_enemies,peak_shots,peak_fx=0,0,0
        pulse=y3.timer.loop(.20,function()
            local s=measure(ctx)
            peak_enemies=math.max(peak_enemies,s.enemies)
            peak_shots=math.max(peak_shots,s.projectiles)
            peak_fx=math.max(peak_fx,s.particles)
            max_enemies=math.max(max_enemies,s.enemies)
            max_projectiles=math.max(max_projectiles,s.projectiles)
            max_particles=math.max(max_particles,s.particles)
            if not last or s.counter_ns-last>=SECOND or s.phase~=previous_phase then
                count=count+1
                emit(ctx,'SOAK30_SAMPLE',s,('ordinal=%d peak_enemies=%d peak_projectiles=%d peak_particles=%d')
                    :format(count,peak_enemies,peak_shots,peak_fx))
                last,previous_phase=s.counter_ns,s.phase
                peak_enemies,peak_shots,peak_fx=0,0,0
            end
        end)
        local balance=0
        while true do
            await(function() return state().can_start and ctx.account.snapshot(1).status=='ready' end,160,'camp account reload')
            wait(14)
            baseline('prepare',1)
            check('camp_balance_reloaded',profile().balance==balance and profile().revision==cycles)
            if (single_heap and cycles==1) or (camp_memory and cycles==9)
                or (full and cycles>=minimum_rounds and field_ticks>=field_goal and late_ticks>=2400)
                or (not full and cycles>0 and load_elapsed(clock())>=DURATION) then break end
            if memory then memory.start_cycle(cycles+1,full) end
            click('start')
            await(function() return state().phase=='battle' and ctx.tick()>0 end,160,'enter native expedition')
            local hero=assert(ctx.combat.hero(1))
            local battle_begin=clock()
            local field_shot=1
            local ticks={600,5400,8400}
            local labels={'early','middle','late'}
            ctx.record('SOAK30_CYCLE_BEGIN',('counter_ns=%d match=%s'):format(battle_begin,state().match_id))
            local function done()
                local now=clock()
                if not capture_open and now-battle_begin>=12*SECOND then
                    capture(ctx,'opening');capture_open=true
                end
                if not capture_mid and now-begin>=DURATION//2 then capture(ctx,'middle');capture_mid=true end
                if full then
                    if ticks[field_shot] and ctx.tick()>=ticks[field_shot] and not ctx.growth.paused() then
                        capture(ctx,('r%d_%s'):format(cycles+1,labels[field_shot]))
                        field_shot=field_shot+1
                    end
                    return false
                end
                return not ctx.growth.paused() and ctx.combat.targetable(hero)
                    and (now-battle_begin>=CYCLE or load_elapsed(now)>=DURATION)
            end
            local function offer(_,weights)
                local levels=ctx.combat.spell_stats(hero).spell_levels
                for _,spell in ipairs({'SP_007','SP_013'}) do
                    if (levels[spell] or 0)==0 then weights[spell]=250 end
                end
            end
            local pilot={speed=1,done=done,allow_defeat=true,measure_screen=full}
            if not full then pilot.offer=offer end
            require('mifa_expedition_check').survey(ctx,wait,check,true,pilot)
            if full then
                local at_boss=state().phase=='boss'
                local reached=ctx.tick()
                check('natural_field_end',reached>0 and ((at_boss and reached==9600) or (not at_boss and reached<=9600 and not ctx.combat.alive(hero))),
                    ('phase=%s field_ticks=%d at_boss=%d'):format(state().phase,reached,at_boss and 1 or 0))
                field_ticks=field_ticks+reached
                late_ticks=late_ticks+math.max(0,reached-7200)
                if at_boss then require('mifa_boss_check').fight(ctx,wait,check,{allow_defeat=true,skip_screenshots=true}) end
            elseif state().phase=='battle' then end_battle(ctx,hero) end
            await(function() return state().phase=='result' and state().save_status=='saved' end,260,'native expedition settlement')
            wait(55)
            local result=state().result
            balance=balance+result.reward
            cycles=cycles+1
            local outcome_ok=(result.reason=='all_down' and result.outcome=='loss')
                or (full and result.reason=='boss_defeated' and result.outcome=='win')
            check('ordinary_settlement',outcome_ok and profile().balance==balance
                and profile().revision==cycles and profile().last.match_id==state().match_id)
            baseline('result',0)
            ctx.record('SOAK30_CYCLE_END',('counter_ns=%d match=%s reward=%d balance=%d revision=%d')
                :format(clock(),state().match_id,result.reward,balance,cycles))
            click('return')
        end
        local finish=clock()
        if full then
            check('measured_field_workload',field_ticks>=field_goal and late_ticks>=2400 and cycles>=minimum_rounds,
                ('field_ticks=%d late_ticks=%d settlements=%d'):format(field_ticks,late_ticks,cycles))
        end
        if single_heap then check('one_natural_camp_return',cycles==1 and state().phase=='prepare')
        else check('elapsed_host_time',finish-begin>=DURATION and cycles>=2) end
        check('representative_battle',activations.choices>0 and activations.SP_003+activations.SP_007+activations.SP_013>0
            and max_enemies>0 and max_projectiles>0 and max_particles>0)
        capture(ctx,'final')
        if memory then pulse:remove();pulse=nil end
        ctx.record('SOAK30_FINISH',('counter_ns=%d elapsed_ns=%d rounds=%d samples=%d balance=%d choices=%d orb=%d imprint=%d vortex=%d max_enemies=%d max_projectiles=%d max_particles=%d')
            :format(finish,finish-begin,cycles,count,balance,activations.choices,activations.SP_003,activations.SP_007,activations.SP_013,
                max_enemies,max_projectiles,max_particles))
        if memory and not full then memory.controls(wait,cycles) end
    end)
    return function(kind,detail)
        if memory then memory.observe(kind,detail) end
        if full then
            local stage
            if kind=='EXPEDITION_STAGE' then
                stage=assert(detail:match('stage=(%d+)')); field_open=true
            elseif field_open and kind=='EXPEDITION_BOSS_ENTER' then
                stage='boss'; field_open=false
            elseif field_open and kind=='TRAINING_PHASE' and detail:match('phase=confirm') then
                stage='defeat'; field_open=false
            end
            if stage then ctx.record('SOAK30_FIELD_STAGE','stage='..stage..' counter_ns='..clock()) end
        end
        if kind=='PACE_CHOICE' then activations.choices=activations.choices+1
        elseif kind=='AREA_CAST' or kind=='CAST_COMMITTED' then
            local spell=detail:match('spell=(SP_%d+)')
            if activations[spell] then activations[spell]=activations[spell]+1 end
        elseif kind=='SOAK30_END' then
            if pulse then pulse:remove() end
            if memory then memory.restore() end
            ctx.restart_watch.restore()
        end
    end
end

return Check
