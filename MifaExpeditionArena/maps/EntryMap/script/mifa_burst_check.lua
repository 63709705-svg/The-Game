-- Native combat check after the event reward is confirmed. Leave the round at its real deadline.
local Check={}

function Check.run(ctx,wait,await,check)
    local combat,enemies,growth=ctx.combat,ctx.enemies,ctx.growth
    enemies.set_ai(false); enemies.set_spawning(false); combat.set_autocast(false)
    assert(not growth.paused() and ctx.training.phase()=='battle','burst check requires an active battle')
    local function living()
        local list={}
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then list[#list+1]=h end
        end
        return list
    end
    local hero
    for _,h in ipairs(living()) do
        if combat.spell_stats(h).ranks.AU_007==1 then hero=h; break end
    end
    assert(hero,'no living recipient of AU_007')
    for _,a in ipairs(combat.enemies()) do combat.remove(a,'burst_setup') end
    for _,h in ipairs(living()) do
        h.unit:stop()
        h.unit:set_point(h==hero and ctx.point(0,0) or ctx.point(-590,220+h.id*142),false)
    end
    local function spawn(x,y,kind,hp)
        for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480},{-650,290}}) do
            local a=enemies.spawn(p[1],p[2],{kind=kind,hp=hp,fixture=true,stationary=true})
            if a then a.unit:set_point(ctx.point(x,y),false); return a end
        end
        error('no navigable native burst fixture')
    end
    local stats=combat.spell_stats(hero)
    check('burst_build_capped',stats.burst_count==2 and stats.burst_gap_ticks==3
        and not combat.apply_upgrade(hero,'AU_007') and combat.spell_stats(hero).ranks.AU_007==1,
        ('source=%d rank=%d shots=%d gap=%d'):format(hero.id,stats.ranks.AU_007,stats.burst_count,stats.burst_gap_ticks))
    local target=spawn(760,0,'EN_001',999)
    local hp=target.unit:get_hp()
    -- Fire with two flight ticks left, so the award interrupts the gap between shots.
    local level=growth.state()
    for _=1,math.ceil((level.threshold-level.xp)/6) do
        spawn(0,0,'EN_005',10).unit:kill_by(hero.unit)
    end
    await(function()
        local drops=growth.orbs()
        return drops[1] and drops[1].flight_remaining==2
    end,10,'no_incoming_burst_reward')
    local started=ctx.tick()
    local first=assert(combat.cast(hero,target))
    assert(first.effect and first.effect:get_handle() and combat.pending_bursts()==1)
    await(growth.paused,4,'ordinary upgrade did not interrupt the volley')
    local frozen=ctx.tick()
    local clock=growth.choice_state(hero.id).clock
    local x,y=first.x,first.y
    wait(16)
    local elapsed=growth.choice_state(hero.id).clock-clock
    check('burst_choice_holds_gap',frozen>started and frozen<started+3 and ctx.tick()==frozen
        and elapsed>=16 and first.x==x and first.y==y and combat.pending_bursts()==1
        and ctx.choice_view.inspect().visible,
        ('source=%d burst=%d first_tick=%d paused_tick=%d control_elapsed=%d'):format(hero.id,first.id,started,frozen,elapsed))
    -- This section inspects spell state. Award-button ownership has its own peer test.
    -- Every client applies these deterministic fixture commands to its synchronized state.
    for seat=1,4 do
        local offer=growth.choice_state(seat)
        if offer.active and offer.reward_id and not offer.submitted then
            assert(growth.submit(seat,ctx.round(),offer.batch_id,offer.reward_id,'UG_006','local_test'))
        end
    end
    local second
    await(function()
        for _,shot in ipairs(combat.projectiles()) do
            if shot.burst==first.id and shot.ordinal==2 then second=shot; return true end
        end
    end,12,'second live SP_003 particle missing')
    check('burst_native_effect_and_gap',ctx.tick()==started+3 and first.key~=second.key and first.source==second.source
        and first.fx==second.fx and first.effect and second.effect
        and first.effect:get_handle()~=second.effect:get_handle() and second.effect:get_handle()~=nil
        and first.damage==second.damage and first.radius==second.radius
        and first.stats.projectile_scale==second.stats.projectile_scale and combat.pending_bursts()==0,
        ('source=%d burst=%d first=%s second=%s first_tick=%d second_tick=%d fx=%d scale=%.5f damage=%.3f')
            :format(hero.id,first.id,first.key,second.key,started,ctx.tick(),first.fx,first.stats.projectile_scale,first.damage))
    await(function() return first.resolved and second.resolved end,24,'two independent projectile receipts missing')
    check('burst_two_hits',target.hits==2 and math.abs(hp-target.unit:get_hp()-first.damage-second.damage)<.02
        and first.hit_actor==target and second.hit_actor==target and not first.effect and not second.effect,
        ('target=%d hits=%d before=%.2f after=%.2f'):format(target.id,target.hits,hp,target.unit:get_hp()))
    if #living()==1 then
        local spare
        if #ctx.roster()==1 then
            for seat=1,4 do if not combat.hero(seat) then spare=seat; break end end
        end
        if spare then
            local pos=ctx.point(-630,510)
            local u=assert(y3.unit.create_unit(hero.player,hero.unit:get_key(),pos,0))
            u:add_state('禁止普攻'); u:add_state('禁止施法')
            combat.register_hero({id=spare,unit=u,player=hero.player})
            ctx.record('BURST_ANCHOR',('mode=fixture seat=%d unit=%d'):format(spare,u:get_id()))
        else
            for seat=1,4 do
                local h=combat.hero(seat)
                if h and h~=hero and combat.revive(h,ctx.point(-630,510)) then break end
            end
        end
    end
    assert(#living()>=2,'burst fixture requires a living observer')
    local after_pair=target.unit:get_hp()
    local orphan=assert(combat.cast(hero,target))
    hero.unit:kill_by(target.unit)
    await(function() return hero.death_recorded end,2,'no native hero death')
    check('burst_death_cancels_waiting',combat.pending_bursts()==0 and orphan.effect and not combat.cast(hero,target),
        ('source=%d burst=%d life=%d'):format(hero.id,orphan.id,hero.life))
    await(function() return orphan.resolved end,24,'first projectile failed to finish after owner death')
    check('burst_airborne_survives_death',target.hits==3 and orphan.hit_actor==target and not orphan.effect
        and not combat.alive(hero) and math.abs(after_pair-target.unit:get_hp()-orphan.damage)<.02,
        ('source=%d burst=%d target=%d hits=%d before=%.2f after=%.2f'):format(hero.id,orphan.id,target.id,target.hits,after_pair,target.unit:get_hp()))
    assert(combat.revive(hero,ctx.point(0,0)) and combat.spell_stats(hero).ranks.AU_007==1)
    local limit=ctx.training.state(hero.id).limit
    await(function() return ctx.tick()==limit-1 end,limit,'missing last battle tick')
    local terminal=assert(combat.cast(hero,target))
    assert(combat.pending_bursts()==1)
    await(function() return ctx.training.phase()=='result' end,120,'training did not finish')
    check('burst_terminal_cleanup',ctx.tick()==limit and not terminal.resolved and terminal.cancel_reason=='round_ended'
        and not terminal.effect and #combat.projectiles()==0 and combat.pending_bursts()==0,
        ('source=%d burst=%d fired=%d ended=%d'):format(hero.id,terminal.id,limit-1,ctx.tick()))
end

return Check
