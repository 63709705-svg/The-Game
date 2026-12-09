-- Four clients play ordinary expeditions using native movement and menu choices.
local Check = {}
local watched = {
    TRAINING_PHASE=true, TRAINING_LOCK=true, EXPEDITION_STAGE=true, CHOICE_WORLD=true,
    GHOST_ENTER=true, RESCUE_START=true, RESCUE_INTERRUPTED=true, RESCUE_COMPLETE=true,
    BOSS_SPAWN=true, BOSS_PHASE=true, BOSS_DEATH=true, BOSS_WARN=true,
}

-- This performance fixture keeps a fresh account for each seat across the in-room
-- return to camp. The editor's native account slot has a shared 500-index limit.
function Check.room_accounts()
    local seats={{},{},{},{}}
    return {
        read=function(player,key) return seats[player:get_id()][key] end,
        write=function(player,key,value) seats[player:get_id()][key]=value end,
        upload=function() end,
    }
end

function Check.start(ctx)
    local stop_counters
    if ctx.expanded_spells then
        stop_counters=require('mifa_perf_check').start(ctx)
    end
    local function stamp(event, detail)
        ctx.record(event, ('counter_ns=%s %s'):format(tostring(python.debug_ns_timestamp()),detail))
    end
    local soak=arg.lua_mifa_party_soak=='yes'
    local short=arg.lua_mifa_camp_profile_short=='yes'
    local profile_closed=false
    if short then
        assert(not soak and arg.lua_mifa_camp_card_preview_capture=='yes' and arg.lua_mifa_camp_card_tracy=='yes')
        y3.sync.onSync('mifa_camp_profile_closed',function(data,source)
            if source:get_id()==1 and type(data)=='table' and data.run==ctx.run then
                assert(data.ok,'public profiler toggles did not complete successfully')
                profile_closed=true
            end
        end)
    end
    local balances={0,0,0,0}
    local function play_round(wait,await,check,owners)
        local round=ctx.round()
        local payouts = {}
        local first_steering,move_while_start_pending
        if arg.lua_mifa_choice_stacks=='yes' and arg.lua_mifa_independent_movement=='yes' then
            -- Old recorded four-seat games first moved on battle tick 1. An extra
            -- network acknowledgment must not postpone that input until tick 7.
            local move=require('mifa_party_movement_check').new(ctx)
            local last
            first_steering=function(tick)
                if tick==last then return end
                last=tick
                move(tick)
            end
            move_while_start_pending=function()
                local tick=ctx.tick()
                if ctx.training.phase()=='battle' and tick%6==1 then first_steering(tick) end
            end
        end
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end,
            move_while_start_pending)
        await(function() return ctx.training.phase()=='battle' end,100,'ordinary expedition did not start')
        local last_tick=-1
        local function wait_and_sample(n)
            for _=1,n do
                local tick=ctx.tick()
                if ctx.frame_profile and arg.lua_mifa_choice_graphics=='yes' then
                    ctx.frame_profile.phase(ctx.growth.paused() and 'choice_graphics' or nil)
                end
                if ctx.growth.paused() then
                    local boundary=ctx.choice_boundary_snapshot
                    stamp('NATURAL_CARD_PULSE','phase=choice'..(boundary and boundary() or ''))
                end
                if tick%20==0 and tick~=last_tick and ctx.training.phase()=='battle' then
                    last_tick=tick
                    local online,living=ctx.expedition.population()
                    local growth=ctx.growth.state()
                    local detail=('mobs=%d online=%d living=%d level=%d xp=%d'):format(
                        #ctx.enemies.targets(),online,living,growth.level,growth.total)
                    if ctx.expanded_spells then
                        local hero_shots=#ctx.combat.projectiles()
                        local _,enemy_shots=ctx.enemies.ranged_counts()
                        detail=detail..(' shots=%d hero_shots=%d enemy_shots=%d areas=%d'):format(
                            hero_shots+enemy_shots,hero_shots,enemy_shots,#ctx.area.instances())
                    end
                    stamp('NATURAL_POP',detail)
                end
                wait(1)
            end
        end
        local pilot={speed=1,allow_defeat=true}
        if ctx.expanded_spells then
            -- Choose from the normal, earned menu. These preferences give each seat a different build.
            local preferences={
                {'SP_013','SP_018','SP_005'},
                {'SP_006','SP_011','SP_002'},
                {'SP_007','SP_004','SP_001'},
                {'SP_007','SP_006','SP_022'},
            }
            pilot.offer=function(state,weights)
                if state.kind~='level' then return end
                for priority,spell in ipairs(preferences[state.seat]) do
                    for _,card in ipairs(state.choices) do
                        if card.id==spell then
                            weights[spell]=(card.category=='new_spell' and 300 or 180)-priority
                        end
                    end
                end
            end
            stamp('NATURAL_INPUT','pool=expanded size='..#require('mifa_spell_build').spells..' builds=seat_preferences account=room_memory')
        end
        if arg.lua_mifa_choice_audio_exposure=='yes' then
            pilot.choice_gate=require('mifa_choice_audio_study').midgame_gate(function()
                local online,living=ctx.expedition.population()
                return ctx.tick(),online,living,#ctx.enemies.targets()
            end)
        end
        if arg.lua_mifa_choice_display=='yes' then pilot.choice_gate=assert(ctx.choice_view.test_display_input) end
        if arg.lua_mifa_choice_pose=='yes' then
            stamp('NATURAL_INPUT','pose=abba seven_control_steps=delayed click_policy=ordinary')
        end
        if arg.lua_mifa_independent_movement=='yes' then
            pilot.steer_party=first_steering or require('mifa_party_movement_check').new(ctx)
            stamp('NATURAL_INPUT','movement=independent avoidance=visible_enemies_and_lanes')
        end
        if short then
            pilot.done=function() return profile_closed and ctx.growth.state().level>=2 and not ctx.growth.paused() end
        end
        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)
        if short then
            check('first_reward_and_profile_closed',profile_closed and ctx.growth.state().level>=2
                and not ctx.growth.paused() and ctx.training.phase()=='battle','source=earned_real_menu')
            stamp('CAMP_PROFILE_SHORT_BOUNDARY','profile_closed=1 battle=1')
            return
        end
        if ctx.expanded_spells then
            for id=1,4 do
                local hero=ctx.combat.hero(id)
                if hero then
                    local slots={}
                    for _,spell in ipairs(hero.build.slots) do
                        slots[#slots+1]=spell..'/'..hero.build[spell]
                    end
                    stamp('NATURAL_BUILD','seat='..id..' slots='..table.concat(slots,','))
                end
            end
        end
        if ctx.frame_profile and arg.lua_mifa_choice_graphics=='yes' then
            ctx.frame_profile.phase(nil)
            ctx.frame_profile.flush()
        end
        if ctx.training.phase()=='boss' then
            require('mifa_boss_check').fight(ctx,wait,check,{allow_defeat=true,skip_screenshots=true})
        end
        await(function() return ctx.training.phase()=='result' end,500,'natural result not reached')
        owners('result',function(id)
            local s=ctx.training.state(id)
            if s.save_status~='saved' or not s.result or not ctx.round_view.inspect().visible then return false end
            local p=ctx.account.snapshot(id).profile
            if not p or not p.last or p.last.match_id~=s.result.match_id
                or p.balance~=balances[id]+s.result.reward then return false end
            payouts[id]={match=s.result.match_id,reward=s.result.reward,balance=p.balance}
            stamp('NATURAL_RESULT',('seat=%d outcome=%s reason=%s match=%s reward=%d balance=%d')
                :format(id,s.result.outcome,s.result.reason,s.result.match_id,s.result.reward,p.balance))
            return true
        end)
        owners('return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
        owners('account_readback',function(id)
            local s=ctx.account.snapshot(id)
            if ctx.round()~=round+1 or ctx.training.phase()~='prepare' or not s or s.status~='ready' then return false end
            local p=s.profile
            if not p or not p.last or p.last.match_id~=payouts[id].match or p.last.total~=payouts[id].reward
                or p.balance~=payouts[id].balance then return false end
            balances[id]=p.balance
            stamp('NATURAL_ACCOUNT',('seat=%d match=%s reward=%d balance=%d'):format(id,p.last.match_id,p.last.total,p.balance))
            return true
        end)
    end
    local deadline_vote={}
    if soak then
        assert(ctx.expanded_spells and arg.lua_mifa_independent_movement=='yes'
            and arg.lua_mifa_choice_stacks~='yes','party soak requires the ordinary expanded four-seat expedition')
        y3.sync.onSync('mifa_party_soak_boundary',function(data,owner)
            if owner:get_id()==1 and type(data)=='table' and data.run==ctx.run and data.round==ctx.round()
                and ctx.training.phase()=='prepare' and type(data.finish)=='boolean' then
                deadline_vote[data.round]=data.finish
            end
        end)
    end
    require('mifa_native_scenario').start(ctx,short and 'CAMP_PROFILE_SHORT' or 'NATURAL',short and 110 or soak and 3000 or 950,function(wait,await,check,owners)
        owners('prepare',function(id)
            local state=ctx.account.snapshot(id)
            if not state or state.status~='ready' or not state.profile then return false end
            return #ctx.roster()==4 and ctx.round_view.inspect().visible and ctx.training.phase()=='prepare'
                and state.profile.balance==0 and state.profile.rank==0 and not state.profile.last
                and (id~=1 or ctx.training.state(id).can_start)
        end)
        if not soak then
            -- Give the collector the same initial lobby interval as previous single-round runs.
            wait(short and 240 or 120)
            play_round(wait,await,check,owners)
            return
        end
        local target_ns=1800*1000000000
        local function clock_ns()
            return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))),'invalid host counter')
        end
        local started=clock_ns()
        ctx.record('PARTY_SOAK_BEGIN',('counter_ns=%s target_ns=%d speed=1'):format(tostring(started),target_ns))
        local cycles=0
        local stop_warm_trace
        while true do
            local round=ctx.round()
            local note=('cycle=%d phase=prepare'):format(cycles)
            assert(round==cycles+1 and ctx.training.phase()=='prepare','wrong camp cycle')
            stamp('PARTY_SOAK_CAMP_ENTER',note)
            wait(120)
            assert(ctx.training.phase()=='prepare' and ctx.training.state(1).can_start,'camp was not ready after settling')
            -- Observe the Lua heap at the quiet camp checkpoint without forcing a collection.
            stamp('PARTY_SOAK_CAMP',note..(' lua_kib=%.3f'):format(collectgarbage('count')))
            y3.player.with_local(function(viewer)
                local counts=require('mifa_soak_memory').sdk_counts(viewer,ctx.choice_view)
                stamp('PARTY_SOAK_CAMP_HANDLES',note..' '..counts)
            end)
            if cycles>0 then
                if ctx.growth_view.report_soak_text then ctx.growth_view.report_soak_text(cycles) end
                -- Only the leader consults elapsed host time. Every client consumes the same camp decision.
                y3.player.with_local(function(p)
                    if p:get_id()==1 then
                        y3.sync.send('mifa_party_soak_boundary',{run=ctx.run,round=round,
                            finish=clock_ns()-started>=target_ns})
                    end
                end)
                await(function() return deadline_vote[round]~=nil end,160,'missing party soak camp decision')
                local finish=deadline_vote[round]
                deadline_vote[round]=nil
                if finish then break end
            end
            if cycles==1 and arg.lua_mifa_party_warm_sources=='yes' then
                y3.player.with_local(function(viewer)
                    if viewer:get_id()==1 then
                        stop_warm_trace=require('mifa_warm_sdk_spans').start(ctx.record,clock_ns)
                    end
                end)
            end
            play_round(wait,await,check,owners)
            cycles=cycles+1
        end
        local finished=clock_ns()
        if stop_warm_trace then stop_warm_trace() end
        ctx.record('PARTY_SOAK_FINISH',('counter_ns=%s cycles=%d elapsed_ns=%s')
            :format(tostring(finished),cycles,tostring(finished-started)))
        if arg.lua_mifa_camp_collection=='yes' then
            -- Post-trial only. Peers provide an idle control while alternate seats collect.
            for _,stage in ipairs({'idle','odd','even','lua'}) do
                y3.player.with_local(function(player)
                    local collect=stage=='odd' and player:get_id()%2==1 or stage=='even' and player:get_id()%2==0
                    local before_kib=collectgarbage('count')
                    stamp('PARTY_CAMP_COLLECT_BEGIN','stage='..stage)
                    local action,ok='idle',true
                    if collect then
                        action='engine'
                        ok=pcall(GameAPI.api_collect_garbage)
                    elseif stage=='lua' then
                        action='lua'
                        collectgarbage('collect')
                    end
                    stamp('PARTY_CAMP_COLLECT_RETURN',('stage=%s action=%s ok=%d before_kib=%.3f after_kib=%.3f')
                        :format(stage,action,ok and 1 or 0,before_kib,collectgarbage('count')))
                end)
                wait(140)
                assert(ctx.training.phase()=='prepare','camp changed during post-trial collection')
                stamp('PARTY_CAMP_COLLECT_SETTLED','stage='..stage)
                y3.player.with_local(function(viewer)
                    local counts=require('mifa_soak_memory').sdk_counts(viewer,ctx.choice_view)
                    stamp('PARTY_CAMP_COLLECT_HANDLES','stage='..stage..' '..counts)
                end)
            end
        end
    end)
    return function(kind,detail)
        if (kind=='NATURAL_END' or kind=='CAMP_PROFILE_SHORT_END') and stop_counters then stop_counters();stop_counters=nil end
        if kind=='CHOICE_INPUT_SENT' or kind=='PACE_CHOICE' or kind=='CHOICE_INPUT_SYNC'
            or kind=='CHOICE_OPEN' or kind=='CHOICE_CLOSE' then
            stamp('NATURAL_CARD_TRACE','action='..kind..' '..detail)
        elseif watched[kind] then
            stamp('NATURAL_MARK','source_event='..kind..' '..detail)
        end
    end
end
return Check
