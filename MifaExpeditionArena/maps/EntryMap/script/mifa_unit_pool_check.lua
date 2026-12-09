-- Optional isolated native experiment. Keep out of active map until selected.
local Probe={}
local function clock() return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp())))) end

function Probe.start(ctx)
    require('mifa_native_scenario').start(ctx,'RESOURCE',700,function(wait,await,check,owners)
        await(function() return ctx.training.state(1).can_start end,240,'camp account not ready')
        assert(#ctx.roster()==1 and ctx.expected_players==1 and arg.lua_mifa_meta_profile=='T'..ctx.run)
        local hero=assert(ctx.hero(1))
        local owner=y3.player.get_by_id(31)
        local base=y3.object.unit[201339863]
        local keys={plain={},pool={}}
        for _,model in ipairs({203042,101479}) do
            keys.plain[model]=base:new(nil,{model=model,poolable=false}).key
            keys.pool[model]=base:new(nil,{model=model,poolable=true}).key
        end
        local origin=hero:get_point()
        local points={}
        for i=1,12 do
            local angle=i*math.pi/6
            points[i]=ctx.point(origin:get_x()+math.cos(angle)*450,origin:get_y()+math.sin(angle)*450)
        end
        local function camp()
            assert(ctx.training.phase()=='prepare' and #ctx.combat.enemies()==0 and #ctx.growth.orbs()==0)
            assert(not ctx.growth.paused() and ctx.account.snapshot(1).profile.balance==0)
        end
        local function hold(stage,block,arm)
            camp()
            collectgarbage('collect')
            local identity=('stage=%s cycle=0 phase=prepare block=%d sink=%s'):format(stage,block,arm)
            local t=clock()
            ctx.record('MEMDIAG_POINT',identity..(' lua_kib=%.3f counter_ns=%d'):format(collectgarbage('count'),t))
            repeat wait(1) until clock()-t>=4000000000
            camp()
            ctx.record('MEMDIAG_POINT_END',identity..' counter_ns='..clock())
        end
        local masks,owned={},{}
        local original=assert(_G.notify_entity_destroyed)
        local counts
        -- Forward unchanged to the SDK. Only count ids enrolled by this test.
        local function notification(kind,id,returned)
            if kind==2 and masks[id] then
                if returned==true or returned==1 then counts.native_returned=counts.native_returned+1
                else counts.native_removed=counts.native_removed+1 end
                masks[id]=nil
            end
            return original(kind,id,returned)
        end
        local function trials()
            _G.notify_entity_destroyed=notification
            for g,order in ipairs({{'plain','pool'},{'pool','plain'},{'pool','plain'},{'plain','pool'}}) do
                for slot,arm in ipairs(order) do
                    local block=(g-1)*2+slot
                    counts={native_returned=0,native_removed=0}
                    local wrappers,dirty,old_raw_alive,alias,wrappers_alive,late_events,new_deaths,raw_still_live=0,0,0,0,0,0,0,0
                    local previous={}
                    hold('resource_before',block,arm)
                    for wave=1,12 do
                        local live={}
                        for i=1,12 do
                            local model=i%3==0 and 101479 or 203042
                            local u=assert(y3.unit.create_unit(owner,keys[arm][model],points[i],0))
                            local initial_state=u:has_state('禁止移动')
                            if u:kv_has('MifaPoolProbeEpoch') or initial_state then dirty=dirty+1 end
                            if u:kv_has('MifaPoolProbeEpoch') then u:kv_remove('MifaPoolProbeEpoch') end
                            if initial_state then u:remove_state('禁止移动') end
                            assert(not u:has_state('禁止移动') and not u:kv_has('MifaPoolProbeEpoch'))
                            u:set_attr('最大生命',40)
                            u:set_attr('生命恢复',0)
                            u:set_hp(40)
                            u:set_alert_range(0)
                            if not u:has_state('禁止普攻') then u:add_state('禁止普攻') end
                            if not u:has_state('禁止施法') then u:add_state('禁止施法') end
                            assert(u:is_alive() and u:get_hp()==40 and u:get_model()==model)
                            local actor=ctx.combat.register_enemy(u,i%3==0 and 'EN_005' or 'EN_001',40)
                            local survivor={actor=actor,unit=u,raw=u.handle,id=u:get_id(),events=0}
                            masks[survivor.id]=true
                            survivor.listener=u:event('单位-死亡',function()
                                if not survivor.active then late_events=late_events+1 end
                                survivor.events=survivor.events+1
                                new_deaths=new_deaths+1
                            end)
                            survivor.active=true
                            owned[survivor]=true
                            live[i]=survivor
                            for _,old in ipairs(previous) do
                                if old.unit==u or old.actor==actor or old.actor.id==actor.id then alias=alias+1 end
                                if ctx.combat.alive(old.actor) or old.unit:is_exist() then wrappers_alive=wrappers_alive+1 end
                                if GameAPI.unit_is_exist(old.raw) then old_raw_alive=old_raw_alive+1 end
                            end
                            u:kv_save('MifaPoolProbeEpoch',block*10000+wave*100+i)
                            u:add_state('禁止移动')
                            u:play_animation('idle1',1,0,-1,true,true)
                            wrappers=wrappers+1
                        end
                        wait(5)
                        for _,x in ipairs(live) do
                            x.active=false
                            x.listener:remove()
                            -- Real Combat.remove drops its separate death event, action state and registry record.
                            ctx.combat.remove(x.actor,'pool_probe')
                            owned[x]=nil
                        end
                        await(function()
                            for _,x in ipairs(live) do
                                if ctx.combat.alive(x.actor) or x.unit:is_exist() then return false end
                            end
                            return true
                        end,120,'actor or SDK wrapper survived retirement')
                        for _,x in ipairs(live) do if GameAPI.unit_is_exist(x.raw) then raw_still_live=raw_still_live+1 end end
                        previous=live
                        wait(8)
                    end
                    previous=nil
                    -- Pool return may intentionally retain native capacity. Here we require at least
                    -- an SDK notification for every entity. Receipts distinguish release vs dormant.
                    await(function() return not next(masks) end,120,'native destroy/return hook incomplete')
                    ctx.record('RESOURCE_POOL_BLOCK',('block=%d sink=%s counts=%d dirty=%d raw_alive_checks=%d stale_wrappers=%d aliases=%d future_callbacks=%d unexpected_deaths=%d native_returned=%d native_removed=%d raw_live_at_retire=%d')
                        :format(block,arm,wrappers,dirty,old_raw_alive,wrappers_alive,alias,late_events,new_deaths,
                            counts.native_returned,counts.native_removed,raw_still_live))
                    assert(wrappers==144 and alias==0 and wrappers_alive==0 and late_events==0 and new_deaths==0)
                    assert(counts.native_returned+counts.native_removed==wrappers)
                    assert((arm=='pool' and counts.native_returned>0) or (arm=='plain' and counts.native_returned==0))
                    hold('resource_after',block,arm)
                end
            end
            hold('idle_before',9,'idle')
            wait(600)
            hold('idle_after',9,'idle')
            if GameAPI.api_collect_garbage then
                GameAPI.api_collect_garbage()
                hold('engine_gc_after',10,'idle')
            end
        end
        local ok,err=xpcall(trials,debug.traceback)
        if not ok then
            for x in pairs(owned) do
                if x.listener then pcall(x.listener.remove,x.listener) end
                pcall(ctx.combat.remove,x.actor,'pool_probe_rollback')
            end
        end
        _G.notify_entity_destroyed=original
        if not ok then error(err) end
        -- Exercise the same pooled model through the real damage, XP and result paths
        -- only after the last Windows comparison, so settlement cannot affect paired blocks.
        owners('pool_start',function() return ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' and ctx.tick()>0 end,160,'semantic battle did not start')
        ctx.enemies.set_spawning(false)
        ctx.enemies.set_ai(false)
        ctx.combat.set_autocast(false)
        local fighter=assert(ctx.combat.hero(1))
        local p=fighter.unit:get_point()
        local old
        for life=1,2 do
            local u=assert(y3.unit.create_unit(owner,keys.pool[203042],ctx.point(p:get_x()+100,p:get_y()),0))
            if u:kv_has('MifaPoolProbeEpoch') then u:kv_remove('MifaPoolProbeEpoch') end
            if u:has_state('禁止移动') then u:remove_state('禁止移动') end
            u:set_alert_range(0)
            if not u:has_state('禁止普攻') then u:add_state('禁止普攻') end
            if not u:has_state('禁止施法') then u:add_state('禁止施法') end
            local target=ctx.combat.register_enemy(u,'EN_001',2)
            assert(ctx.combat.alive(target) and u:get_hp()==2 and target.hits==0 and target.deaths==0)
            if old then
                local ok,reason=ctx.combat.resolve('pool_old_life','spell',fighter,old,2)
                assert(not ok and reason=='stale_actor' and u:get_hp()==2 and target.hits==0)
            end
            local shot=assert(ctx.combat.cast(fighter,target))
            await(function() return target.death_recorded and target.xp_orb_id~=nil end,120,'native spell did not produce a drop')
            local duplicate,reason=ctx.growth.on_enemy_death(target,p:get_x(),p:get_y())
            assert(not duplicate and reason=='already_dropped')
            await(function() return ctx.growth.state().total==4*life and #ctx.growth.orbs()==0 end,160,'natural XP pickup did not settle once')
            await(function() return not u:is_exist() end,160,'dead unit wrapper survived retirement')
            assert(target.hits==1 and target.deaths==1)
            ctx.record('RESOURCE_POOL_LIFE',('life=%d actor=%d spell=%s drop=%s hits=1 deaths=1 total=%d stale_alias=%d')
                :format(life,target.id,shot.key,target.xp_orb_id,ctx.growth.state().total,old and old.unit==u and 1 or 0))
            old=target
        end
        local killer=assert(y3.unit.create_unit(owner,keys.pool[203042],fighter.unit:get_point(),0))
        local attacker=ctx.combat.register_enemy(killer,'EN_001',30)
        local ok,reason=ctx.combat.melee(attacker,fighter,fighter.unit:get_hp()+1000,320)
        if not ok then
            assert(reason=='blocked' or reason=='range')
            fighter.unit:kill_by(killer)
        end
        await(function() local state=ctx.training.state(1);return state.phase=='result' and state.save_status=='saved' end,
            360,'normal result not saved')
        local result=ctx.training.state(1).result
        local balance=ctx.account.snapshot(1).profile.balance
        assert(result.outcome=='loss' and balance==result.reward)
        -- Allow the newly mounted native result page to present before sending
        -- its first touch. An engine touch acknowledgement only means delivery.
        wait(55)
        for attempt=1,3 do
            if ctx.round()==2 then break end
            await(function()
                local s=ctx.training.state(1)
                local b=ctx.round_view.inspect().buttons['return']
                return s.phase=='result' and s.save_status=='saved' and s.can_return and b and b.visible and b.enabled
            end,160,'saved result return button did not become ready')
            owners('pool_return_'..attempt,function() return ctx.round_view.test_native_click('return') end)
            for _=1,40 do
                if ctx.round()==2 then break end
                wait(1)
            end
        end
        await(function() return ctx.training.state(1).can_start and ctx.round()==2 end,240,'normal return failed')
        assert(#ctx.combat.enemies()==0 and #ctx.growth.orbs()==0 and ctx.account.snapshot(1).profile.balance==balance)
        ctx.record('RESOURCE_POOL_SEMANTICS',('lives=2 total_xp=8 reward=%d balance=%d round=%d'):format(result.reward,balance,ctx.round()))
        check('pool_probe_complete',true,'blocks=8 units=1152')
    end)
end
return Probe

