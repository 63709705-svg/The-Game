-- Native-room observer only. Persistent ordinary-camp timers never belong to
-- a battle. Track timers born in both the ordinary and boss combat phases.
local Audit={}
function Audit.watch(ctx)
    local ctl=ctx.training
    local phase={phase=function()
        local current=ctl.phase()
        if current=='boss' then return 'battle' end
        return current
    end}
    local watch=require('mifa_restart_check').watch(ctx,phase,'HANDOFF_RESTART')
    local first=ctx.round()
    local old={}
    local function finish(wait,await,check,owners)
        await(function()return ctl.state(1).can_return end,240,'victory_saves_pending')
        owners('remember_owner_receipt',function(id)
            local s=ctl.state(id)
            local p=ctx.account.snapshot(id).profile
            if not p or not p.last or s.save_status~='saved' then return false end
            if s.result.outcome~='win' or p.last.match_id~=s.result.match_id then return false end
            old[id]={result=s.result,money=p.balance,revision=p.revision}
            ctx.record('HANDOFF_RESTART_CREDIT',('owner=%d match=%s reward=%d balance=%d revision=%d')
                :format(id,s.result.match_id,s.result.reward,p.balance,p.revision))
            return true
        end)
        owners('return_after_victory',function(id)
            return id~=1 or ctx.round_view.test_native_click('return')
        end)
        await(function()return ctx.round()==first+1 and ctl.phase()=='prepare' end,160,'camp_did_not_reopen')
        owners('next_round_role',function(id)
            return ctx.role_selection.chosen(id) or ctx.role_view.test_native_click('CH_001')
        end)
        await(function()return ctl.state(1).can_start end,160,'new_roles_not_ready')
        owners('restart_battle',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.round()==first+1 and ctl.phase()=='battle' and ctx.tick()>=1 end,160,'new_battle_did_not_start')
        local function sample(id,stage)
            local s=watch.measure()
            local warnings,shots=ctx.enemies.ranged_counts()
            local hazards=ctx.boss.state().attacks
            local queue=#ctx.growth.queue(id)
            local pending=ctx.growth.has_pending_rewards()
            ctx.record('HANDOFF_RESTART_OBJECTS',('owner=%d stage=%s round=%d tick=%d old_units=%d old_particles=%d old_timers=%d stale=%d queue=%d pending=%d ranged_warn=%d ranged_shot=%d boss_warn=%d boss_shot=%d')
                :format(id,stage,ctx.round(),ctx.tick(),s.old_units,s.old_particles,s.old_timers,s.stale_callbacks,
                    queue,pending and 1 or 0,warnings,shots,hazards.pending_count,hazards.shot_count))
            return s.old_units+s.old_particles+s.old_timers+s.stale_callbacks+queue+warnings+shots+hazards.pending_count+hazards.shot_count==0 and not pending
        end
        owners('old_objects_at_restart',function(id)assert(sample(id,'entry'),'old resource at entry');return true end)
        owners('replay_old_victory',function(id)
            local saved=assert(old[id])
            local before=ctx.account.snapshot(id).profile
            assert(before.balance==saved.money and before.revision==saved.revision)
            local ok,code=ctx.account.settle(id,saved.result)
            local after=ctx.account.snapshot(id).profile
            ctx.record('HANDOFF_RESTART_REPLAY',('owner=%d old_match=%s current_match=%s code=%s before=%d after=%d rev_before=%d rev_after=%d')
                :format(id,saved.result.match_id,ctl.state(id).match_id,tostring(code),before.balance,after.balance,before.revision,after.revision))
            assert(ok and code=='already_present' and after.balance==saved.money and after.revision==saved.revision
                and saved.result.match_id~=ctl.state(id).match_id and after.last.match_id==saved.result.match_id)
            return true
        end)
        wait(20)
        owners('old_objects_after_replay',function(id)assert(sample(id,'after_replay'),'old resource after replay');return true end)
        check('new_battle_runs',ctx.tick()>=21 and ctl.phase()=='battle')
        watch.restore()
    end
    return {finish=finish}
end
return Audit
