-- A separate acceptance namespace begins with a v1 profile. Ordinary expeditions never seed an account.
local Meta=require 'mifa_account'
local Check={}
function Check.seed(player,ns,record)
    local ok,code=Meta.seed_legacy(player,ns,{balance=350,rank=4,hunt_unlocked=false,paid={['legacy.r1']=true}})
    if not ok then record('ACCOUNT_EDGE_END','cases=0 failures=1 owners=1 code='..code);error(code) end
end
function Check.start(ctx)
    require('mifa_native_scenario').start(ctx,'ACCOUNT_EDGE',120,function(wait,await,check,owners)
        local function status() return ctx.account.snapshot(1) end
        local function click(action)
            local attempts=0
            owners('click_'..action,function()
                attempts=attempts+1
                if attempts==2 or attempts==100 then
                    local view=ctx.round_view.inspect()
                    local b=view.buttons[action]
                    ctx.record('ACCOUNT_EDGE_INPUT',('action=%s tab=%s round=%d visible=%s enabled=%s')
                        :format(action,tostring(view.meta.tab),ctx.round(),tostring(b and b.visible),tostring(b and b.enabled)))
                end
                return ctx.round_view.test_native_click(action)
            end)
        end
        local shot=require('mifa_account_capture_gate').new(ctx,wait)
        wait(110)
        check('unread_profile_is_preserved',status().status=='load_failed' and not ctx.training.state(1).can_start)
        shot('read_error');wait(8)
        click('retry_profile')
        await(function() return status().status=='ready' end,100,'load old profile')
        local old=status().profile
        check('v1_migrated',old.version==2 and old.migrated and old.rank==4 and old.balance==350 and not old.hunt_unlocked)
        local store=Meta.open(y3.player.get_by_id(1),nil,arg.lua_mifa_meta_profile)
        local ok,code,p=store.settle({match_id='legacy.r1',player_id=1,outcome='win',reason='boss_defeated',ticks=9601,kills=0,
            personal_kills=0,level=1,xp=0,total_xp=0,seal_success=false})
        check('legacy_match_already_paid',ok and code=='already_present' and p.balance==350 and p.revision==old.revision)
        wait(10);shot('migrated');wait(8)
        click('research');wait(6);shot('before_max');wait(6)
        click('buy')
        await(function() return ctx.round_view.inspect().meta.status=='saving' end,60,'saving message')
        if arg.lua_mifa_capture=='yes' then
            -- The real queued purchase otherwise leaves its transient saving state after six steps.
            local step=ctx.account.step
            assert(status().status=='saving')
            ctx.account.step=function() if status().status~='saving' then return step() end end
            local ok,err=pcall(shot,'saving')
            ctx.account.step=step
            assert(ok,err)
            assert(status().status=='saving')
        end
        await(function() return status().status=='purchase_failed' end,100,'retry pending purchase')
        wait(10);shot('purchase_error');wait(8)
        click('retry_profile')
        await(function() return status().status=='ready' and status().profile.rank==5 end,100,'max rank persisted')
        wait(12)
        local u=ctx.round_view.inspect().meta
        check('max_rank_disabled',u.rank==5 and u.permanent_percent==25 and u.balance==50 and not u.buttons.buy.enabled
            and not ctx.account.request(1,ctx.round(),'buy','capped',status().profile.revision))
        shot('max_rank');wait(7)
        click('prepare');wait(8);click('start')
        await(function() return ctx.training.phase()=='battle' end,100,'edge battle')
        check('max_rank_damage',math.abs(ctx.combat.spell_stats(ctx.combat.hero(1)).damage-12.5)<.001)
        local h=ctx.combat.hero(1)
        local enemy=assert(ctx.enemies.spawn(720,0,{kind='EN_001',fixture=true,stationary=true}))
        h.unit:kill_by(enemy.unit)
        await(function() return ctx.training.phase()=='result' and ctx.training.state(1).save_status=='saved' end,160,'loss settlement')
        local ended=status().profile
        check('no_seal_no_unlock',not ended.hunt_unlocked and ended.quest_progress==0 and ended.balance==90 and ended.rank==5
            and ended.last.base==40 and ended.last.bonus==0 and ended.last.outcome=='loss')
        wait(12);shot('partial_loss');wait(8)
        click('return')
        await(function() return ctx.round()==2 and status().status=='ready' end,120,'return after defeat')
        wait(12)
        click('tasks')
        await(function() return ctx.round_view.inspect().meta.tab=='tasks' end,120,'reopened tasks')
        check('tasks_after_return',ctx.round_view.inspect().meta.balance==90)
        click('research')
        await(function() return ctx.round_view.inspect().meta.tab=='research' end,120,'reopened research')
        check('research_after_return',ctx.round_view.inspect().meta.rank==5)
    end)
end
return Check
