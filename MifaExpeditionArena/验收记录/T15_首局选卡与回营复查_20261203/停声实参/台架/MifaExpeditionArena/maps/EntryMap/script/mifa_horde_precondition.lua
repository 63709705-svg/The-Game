-- Two equally timed first rounds. Only the treatment gets the real horde.
-- All branch decisions use the shared control clock; native QPC is evidence only.
local Check={}
function Check.run(ctx,treatment,run_horde,advance,kite,wait,await,owners,install_counter)
    local c,g=ctx.combat,ctx.growth
    local first=ctx.round()
    local elapsed=0
    local timer=y3.timer.loop(.05,function() elapsed=elapsed+1 end)
    local function receipt(event,detail)
        ctx.record(event,('group=%s elapsed=%d counter_ns=%s %s'):format(treatment,elapsed,
            tostring(python.debug_ns_timestamp()),detail or ''))
    end
    assert(#ctx.enemies.targets()==0,'ordinary enemies entered before first-round exposure')
    receipt('HORDE_PRIME_BEGIN',('first_round=%d'):format(first))
    if treatment=='live' then
        ctx.enemies.set_spawning(true)
        run_horde(true)
    else
        ctx.seek_overlap(7199)
        advance(120,kite)
        advance(35,kite)
        advance(85,kite)
        assert(#ctx.enemies.targets()==0 and #c.projectiles()==0,'empty exposure unexpectedly spawned units or shots')
    end
    local level=g.state()
    assert(ctx.tick()==7439,'first-round exposure must be 240 active combat ticks')
    receipt('HORDE_PRIME_EXPOSURE',('first_round=%d active_ticks=240 enemies=%d shots=%d areas=%d shards=%d xp=%d')
        :format(first,#ctx.enemies.targets(),#c.projectiles(),#ctx.area.instances(),#g.orbs(),level.total))
    assert(ctx.training.finish('loss'),'first-round ordinary result transition failed')
    await(function() return ctx.training.state(1).can_return end,170,'all four first-round save receipts')
    assert(elapsed<=440,'first-round settlement exceeds matched 22s control-clock window')
    await(function() return elapsed>=440 end,440,'matched first-round wait')
    local warnings,spit=ctx.enemies.ranged_counts()
    assert(#c.heroes()==0 and #c.enemies()==0 and #ctx.enemies.targets()==0 and #c.projectiles()==0
        and #ctx.area.instances()==0 and #g.orbs()==0 and warnings==0 and spit==0,'first-round objects remained')
    receipt('HORDE_PRIME_CLEAN',('first_round=%d heroes=0 enemies=0 shots=0 areas=0 shards=0 ranged=0'):format(first))
    timer:remove()
    install_counter()
    owners('prep_return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
    await(function() return ctx.round()==first+1 and ctx.training.state(1).can_start end,160,'fresh prepare')
    local fresh=g.state()
    assert(ctx.tick()==0 and fresh.total==0 and #c.enemies()==0 and #c.projectiles()==0 and #ctx.area.instances()==0,
        'second battle did not reset its field')
    receipt('HORDE_PRIME_COMPLETE',('first_round=%d second_round=%d ready_tick=0'):format(first,ctx.round()))
    -- The return sync changes the round before the native prepare button accepts touch.
    -- Allow the new panel to render and only retry while the actual match is still in camp.
    wait(14)
    owners('prep_start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
    local waiting=0
    await(function()
        if ctx.training.phase()=='battle' then return true end
        waiting=waiting+1
        if waiting%20==0 then
            y3.player.with_local(function(viewer)
                if viewer:get_id()==1 then ctx.round_view.test_native_click('start') end
            end)
        end
        return false
    end,100,'start measured second battle')
end
return Check
