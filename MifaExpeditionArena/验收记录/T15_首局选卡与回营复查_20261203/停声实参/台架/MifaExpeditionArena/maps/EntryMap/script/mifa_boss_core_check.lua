-- Isolated edge case only. Stage an unusually large hit through the same native HP writer as a spell.
local Check={}
local function deal(ctx,amount,suffix)
    local boss=assert(ctx.boss.state().actor)
    local key=('r%d.bossedge.%s'):format(ctx.round(),suffix)
    local ok,why=ctx.combat.resolve(key,'spell',ctx.combat.hero(1),boss,amount)
    assert(ok,why)
    return key
end

-- Schedule the lethal pair before production decisions for the same battle tick.
function Check.lethal(ctx,wait,await,check)
    local boss=assert(ctx.boss.state().actor)
    local h=ctx.combat.hero(1)
    local saved=ctx.boss.state()
    local fired=false
    ctx.next_boss_step(function()
        local key=deal(ctx,boss.unit:get_hp()+1,'same_tick_lethal')
        assert(ctx.boss.state().defeated and not boss.unit:is_alive())
        h.unit:kill_by(boss.unit)
        local state=ctx.boss.state()
        ctx.record('BOSS_EDGE_LETHAL',('key=%s target=%d player=%d prior_phase=%d final_phase=%d prior_hp=%.2f common_tick=%d hero_alive=%d boss_alive=%d warnings=%d shots=%d')
            :format(key,boss.id,h.id,saved.phase,state.phase,saved.hp,ctx.tick(),h.unit:is_alive() and 1 or 0,
                boss.unit:is_alive() and 1 or 0,state.attacks.pending_count,state.attacks.shot_count))
        fired=not h.unit:is_alive() and saved.phase==state.phase and
            state.threshold35==saved.threshold35 and state.threshold70==saved.threshold70 and
            state.attacks.pending_count==0 and state.attacks.shot_count==0
    end)
    await(function() return fired end,15,'same-tick native deaths missing')
    check('boss_lethal_preserves_phase_and_clears_dangers',fired)
end

function Check.run(ctx,wait,await,check)
    local b,c=ctx.boss,ctx.combat
    local boss,h=assert(b.state().actor),c.hero(1)
    c.set_autocast(false)
    assert(b.state().phase==1 and boss.unit:get_hp()==b.state().max_hp,'start boss edge from full HP')
    -- Open lanes toward +Y retain the side rays past the start of the next windup.
    local p=boss.unit:get_point()
    h.unit:stop()
    h.unit:set_point(ctx.point(p:get_x(),p:get_y()+650),false)
    local function overlap()
        local s=b.state().attacks
        return s.pending_count>0 and s.shot_count>0
    end
    await(overlap,250,'old volley and next warning did not overlap')
    local crossed=false
    local originals={}
    ctx.next_boss_step(function()
        local prior=b.state()
        assert(prior.phase==1 and prior.attacks.pending_count>0 and prior.attacks.shot_count>0)
        local unfired={}
        for _,w in ipairs(prior.attacks.warnings) do unfired[#unfired+1]=w.key end
        for _,s in ipairs(prior.attacks.shots) do originals[s.key]=s end
        local key=deal(ctx,prior.hp-prior.max_hp*.30,'skip_to_three')
        local after=b.state()
        local surviving={}
        for _,s in ipairs(after.attacks.shots) do
            local old=assert(originals[s.key],'unexpected shot')
            assert(old.fired==s.fired and old.expires==s.expires and old.x==s.x and old.y==s.y)
            surviving[#surviving+1]=s.key
        end
        ctx.record('BOSS_EDGE_SKIP',('key=%s target=%d from=%d to=%d before=%.2f after=%.2f max_hp=%d warnings=%s surviving=%s until_tick=%d')
            :format(key,boss.id,prior.phase,after.phase,prior.hp,after.hp,after.max_hp,
                table.concat(unfired,','),table.concat(surviving,','),after.transition_until))
        crossed=after.phase==3 and after.threshold70 and after.threshold35 and after.attacks.pending_count==0
            and #surviving==prior.attacks.shot_count
    end)
    await(function() return crossed end,8,'phase cascade')
    check('boss_one_transition_across_both_thresholds',crossed)
    wait(2)
    local moving=false
    for _,s in ipairs(b.state().attacks.shots) do
        local old=originals[s.key]
        if old and math.abs(s.x-old.x)+math.abs(s.y-old.y)>0 then
            ctx.record('BOSS_EDGE_FLIGHT',('key=%s before_x=%.3f before_y=%.3f x=%.3f y=%.3f fired=%d expires=%d')
                :format(s.key,old.x,old.y,s.x,s.y,s.fired,s.expires))
            moving=true
        end
    end
    check('boss_old_flight_continues_during_transition',moving and ctx.tick()<b.state().transition_until)
    local until_tick=b.state().transition_until
    deal(ctx,1,'no_reentry')
    check('boss_same_phase_hit_does_not_replay',b.state().phase==3 and until_tick==b.state().transition_until)
    -- Bring the boss into the same native mark used on ordinary enemies. No raw HP writes here.
    if c.spell_stats(h,'SP_007').spell_level==0 then assert(c.apply_upgrade(h,'SP_007')) end
    if c.spell_stats(h,'SP_013').spell_level==0 then assert(c.apply_upgrade(h,'SP_013')) end
    local body=boss.unit:get_point()
    h.unit:set_point(body:get_point_offset_vector(0,160),false)
    h.unit:set_facing(0,0)
    local before=boss.unit:get_hp()
    local mark=assert(c.cast_spell(h,'SP_007'))
    await(function() return mark.ended end,42,'mark did not resolve')
    check('boss_triggers_mark_and_loses_native_hp',mark.ended=='contact' and mark.hits==1 and
        math.abs(before-boss.unit:get_hp()-mark.damage)<.02,'area='..mark.id)
    before=boss.unit:get_hp()
    local shot=assert(c.cast(h))
    await(function() return shot.resolved end,22,'orb did not resolve')
    check('boss_is_native_orb_autotarget',shot.aim==boss.id and shot.hit_actor==boss and boss.unit:get_hp()<before,'key='..shot.key)
    before=boss.unit:get_hp()
    local vortex=assert(c.cast_spell(h,'SP_013'))
    await(function() return vortex.pulse>0 end,16,'vortex did not pulse')
    check('boss_is_native_vortex_autotarget',vortex.hits>=1 and boss.unit:get_hp()<before,'area='..vortex.id)
    -- The distant player stays inside the authored map. The boss gives notice and returns to a clear point.
    local old=boss.unit:get_point()
    h.unit:stop()
    h.unit:set_point(ctx.point(-2600,200),false)
    await(function() return boss.unit:get_point():get_distance_with(h.unit:get_point())<1150 end,185,'boss never returned')
    local returned=boss.unit:get_point()
    local distance=returned:get_distance_with(h.unit:get_point())
    check('boss_returns_at_playable_range',old:get_distance_with(returned)>3000 and distance>=600 and distance<=1100
        and h.unit:can_walk_to(h.unit:get_point(),returned),('distance=%.2f'):format(distance))
    Check.lethal(ctx,wait,await,check)
end
return Check
