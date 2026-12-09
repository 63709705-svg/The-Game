-- Four clients play one ordinary expedition. The only actions are movement and menu choices.
local Check = {}
local watched = {
    TRAINING_PHASE=true, TRAINING_LOCK=true, EXPEDITION_STAGE=true, CHOICE_WORLD=true,
    GHOST_ENTER=true, RESCUE_START=true, RESCUE_INTERRUPTED=true, RESCUE_COMPLETE=true,
    BOSS_SPAWN=true, BOSS_PHASE=true, BOSS_DEATH=true, BOSS_WARN=true,
}

function Check.start(ctx)
    local function stamp(event, detail)
        ctx.record(event, ('counter_ns=%s %s'):format(tostring(python.debug_ns_timestamp()),detail))
    end
    require('mifa_native_scenario').start(ctx,'NATURAL',950,function(wait,await,check,owners)
        local payouts = {}
        owners('prepare',function(id)
            local state=ctx.account.snapshot(id)
            if not state or state.status~='ready' or not state.profile then return false end
            return #ctx.roster()==4 and ctx.round_view.inspect().visible and ctx.training.phase()=='prepare'
                and state.profile.balance==0 and state.profile.rank==0 and not state.profile.last
                and (id~=1 or ctx.training.state(id).can_start)
        end)
        -- Keep the real lobby visible briefly while the external collector binds seat logs.
        wait(120)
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
                    stamp('NATURAL_POP',('mobs=%d online=%d living=%d level=%d xp=%d'):format(
                        #ctx.enemies.targets(),online,living,growth.level,growth.total))
                end
                wait(1)
            end
        end
        local pilot={speed=1,allow_defeat=true}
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
        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)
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
            if not p or not p.last or p.last.match_id~=s.result.match_id or p.balance~=s.result.reward then return false end
            payouts[id]={match=s.result.match_id,reward=s.result.reward}
            stamp('NATURAL_RESULT',('seat=%d outcome=%s reason=%s match=%s reward=%d balance=%d')
                :format(id,s.result.outcome,s.result.reason,s.result.match_id,s.result.reward,p.balance))
            return true
        end)
        owners('return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
        owners('account_readback',function(id)
            local s=ctx.account.snapshot(id)
            if ctx.round()~=2 or ctx.training.phase()~='prepare' or not s or s.status~='ready' then return false end
            local p=s.profile
            if not p or not p.last or p.last.match_id~=payouts[id].match or p.balance~=payouts[id].reward then return false end
            stamp('NATURAL_ACCOUNT',('seat=%d match=%s reward=%d balance=%d'):format(id,p.last.match_id,p.last.total,p.balance))
            return true
        end)
    end)
    return function(kind,detail)
        if kind=='CHOICE_INPUT_SENT' or kind=='PACE_CHOICE' or kind=='CHOICE_INPUT_SYNC'
            or kind=='CHOICE_OPEN' or kind=='CHOICE_CLOSE' then
            stamp('NATURAL_CARD_TRACE','action='..kind..' '..detail)
        elseif watched[kind] then
            stamp('NATURAL_MARK','source_event='..kind..' '..detail)
        end
    end
end
return Check
