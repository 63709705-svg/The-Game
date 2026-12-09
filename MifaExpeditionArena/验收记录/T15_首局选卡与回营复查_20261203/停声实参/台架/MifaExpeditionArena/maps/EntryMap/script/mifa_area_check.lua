-- Call in a fresh training battle. The parent scenario owns start, result and restart.
local Check={}
local MARK,VORTEX='SP_007','SP_013'

local function place(ctx,actor,x,y)
    actor.unit:stop()
    actor.unit:set_point(ctx.point(x,y),false)
end
local function hp(actor) return actor.unit:get_hp() end
local function near(a,b) return math.abs(a-b)<.02 end
local function picture(ctx,name)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(viewer)
        if viewer:get_id()==1 then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','build_'..ctx.run..'_'..name,1600,900)
        end
    end)
end

function Check.run(ctx,wait,await,check)
    local combat,area,growth=ctx.combat,ctx.area,ctx.growth
    local hero=assert(combat.hero(1))
    assert(ctx.training.phase()=='battle' and combat.alive(hero) and not growth.paused())
    ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);combat.set_autocast(false)
    for _,enemy in ipairs(combat.enemies()) do combat.remove(enemy,'area_setup') end
    assert(#area.instances()==0,'start area checks in a clean round')
    local function tick_at(t)
        await(function() return ctx.tick()>=t end,math.max(0,t-ctx.tick())+12,'area_battle_clock')
        assert(ctx.tick()==t,'skipped_area_test_tick')
    end
    local function own(h,spell)
        if combat.spell_stats(h,spell).spell_level==0 then assert(combat.apply_upgrade(h,spell)) end
    end
    own(hero,MARK);own(hero,VORTEX)
    local spare
    for seat=2,4 do
        if not combat.hero(seat) then
            local u=assert(y3.unit.create_unit(hero.player,hero.unit:get_key(),ctx.point(-300,580),0))
            u:add_state('禁止普攻');u:add_state('禁止施法')
            spare=combat.register_hero({id=seat,unit=u,player=hero.player})
            break
        end
    end
    local mate=assert(combat.hero(2),'native friendly-fire target')
    local function park()
        for seat=2,4 do
            local a=combat.hero(seat)
            if combat.alive(a) then place(ctx,a,-500,350+seat*135) end
        end
    end
    park()
    local function spawn(x,y,h,kind)
        for _,p in ipairs({{x,y},{550,-370},{-420,190},{120,-600},{600,480}}) do
            local a=ctx.enemies.spawn(p[1],p[2],{kind=kind or 'EN_001',hp=h or 900,fixture=true,stationary=true})
            if a then place(ctx,a,x,y);return a end
        end
        error('no_navigable_area_fixture')
    end
    -- The event itself owns three named props. Use its native template/model and
    -- the same registered objective class here so this test cannot award a second event.
    local u=assert(y3.unit.create_unit(y3.player.get_by_id(31),201339863,ctx.point(0,-500),180))
    u:replace_model(100065);u:set_name('缚兽封像');u:set_alert_range(0)
    for _,flag in ipairs({'禁止普攻','禁止移动','禁止施法','无法被攻击'}) do u:add_state(flag) end
    local statue=combat.register_objective(u,'OB_009',900)
    local enemy,outside=spawn(510,0),spawn(540,300)
    local function positions(zone,stage)
        for _,actor in ipairs({hero,mate,statue,enemy,outside}) do
            local p=actor.unit:get_point()
            ctx.record('AREA_PROBE_TARGET',('id=%d stage=%s actor=%d team=%s x=%.2f y=%.2f hp=%.2f eligible=%d')
                :format(zone.id,stage,actor.id,actor.team,p:get_x(),p:get_y(),hp(actor),combat.targetable(actor) and 1 or 0))
        end
    end
    place(ctx,hero,0,0);hero.unit:set_facing(0,0)
    local source=hero.unit:get_point()
    local rear=source:get_point_offset_vector((hero.unit:get_facing()+180)%360,160)
    local m=assert(combat.cast_spell(hero,MARK))
    check('area_mark_rear_and_native_radii',near(m.x,rear:get_x()) and near(m.y,rear:get_y())
        and m.trigger>0 and m.trigger<m.radius and near(m.trigger,75*combat.spell_stats(hero,MARK).size_multiplier)
        and m.effects[1]:get_handle() and m.effects[2]:get_handle() and area.fx_count()==2,
        ('id=%d x=%.2f y=%.2f radius=%.2f trigger=%.2f'):format(m.id,m.x,m.y,m.radius,m.trigger))
    tick_at(m.born+8);picture(ctx,'mark');wait(2)
    place(ctx,mate,m.x+16,m.y);place(ctx,hero,m.x-36,m.y)
    place(ctx,statue,m.x,m.y+28);place(ctx,outside,m.x,m.y+m.radius+24)
    positions(m,'waiting')
    local h0,f0,o0,t0,e0=hp(hero),hp(mate),hp(outside),hp(statue),hp(enemy)
    tick_at(m.expires-1)
    check('area_mark_players_and_seal_do_not_trigger',not m.ended and m.pulse==0 and #m.effects==2
        and hp(hero)==h0 and hp(mate)==f0 and hp(statue)==t0)
    place(ctx,enemy,m.x,m.y)
    positions(m,'contact')
    tick_at(m.expires)
    check('area_mark_contact_and_timeout_once',m.ended=='contact' and m.pulse==1 and m.hits==3
        and near(e0-hp(enemy),m.damage) and near(f0-hp(mate),m.damage*.1)
        and near(t0-hp(statue),m.damage) and hp(hero)==h0 and hp(outside)==o0 and #m.effects==0,
        ('id=%d pulse=%d enemy=%d seal=%d ally=%d hits=%d'):format(m.id,m.pulse,enemy.id,statue.id,mate.id,m.hits))
    local ok=combat.area_hit(m,2,enemy,m.damage)
    check('area_closed_receipt_rejected',not ok and near(e0-hp(enemy),m.damage))
    place(ctx,hero,0,0);hero.unit:set_facing(0,0);park()
    local timeout=assert(combat.cast_spell(hero,MARK))
    place(ctx,enemy,timeout.x,timeout.y+(timeout.trigger+timeout.radius)/2)
    place(ctx,statue,620,100);place(ctx,outside,610,350)
    positions(timeout,'timeout')
    local before=hp(enemy)
    tick_at(timeout.expires-1)
    check('area_mark_outer_band_waits',timeout.pulse==0 and hp(enemy)==before)
    tick_at(timeout.expires)
    check('area_mark_timed_blast',timeout.pulse==1 and timeout.ended=='timeout' and timeout.hits==1
        and near(before-hp(enemy),timeout.damage),('id=%d target=%d'):format(timeout.id,enemy.id))

    tick_at(timeout.expires+18)
    place(ctx,hero,150,0);place(ctx,enemy,510,0)
    place(ctx,statue,690,340);place(ctx,outside,880,0)
    local v=assert(combat.cast_spell(hero,VORTEX,enemy))
    local vx,vy=v.x,v.y
    -- Start the reward flight before the first pulse; the collector is moved below.
    local xp=growth.state()
    for _=1,math.ceil((xp.threshold-xp.xp)/6) do spawn(150,0,10,'EN_005').unit:kill_by(hero.unit) end
    place(ctx,enemy,vx+165,vy)
    tick_at(v.born+4);picture(ctx,'vortex');wait(2)
    place(ctx,hero,420,0);place(ctx,enemy,vx,vy);place(ctx,statue,540,55);place(ctx,mate,490,-50)
    positions(v,'pulse1')
    check('area_vortex_native_body_and_boundary',v.pulse==0 and #v.effects==3 and v.effects[1]:get_handle()
        and v.effects[2]:get_handle() and v.effects[3]:get_handle() and v.effects[1]:get_handle()~=v.effects[2]:get_handle()
        and near(v.radius,combat.spell_stats(hero,VORTEX).radius),('id=%d x=%.2f y=%.2f radius=%.2f'):format(v.id,vx,vy,v.radius))
    h0,f0,t0,e0=hp(hero),hp(mate),hp(statue),hp(enemy)
    -- Freeze using the normal pickup and team-choice path during a pending pulse.
    await(growth.paused,4,'no_area_choice_pause')
    local frozen,control=ctx.tick(),growth.choice_state(1).clock
    wait(14)
    check('area_choice_pauses_effect_and_pulses',ctx.tick()==frozen and frozen<v.born+10
        and growth.choice_state(1).clock-control>=14 and v.pulse==0 and hp(enemy)==e0
        and not combat.cast_spell(hero,MARK) and ctx.choice_view.inspect().visible,
        ('id=%d frozen=%d control=%d'):format(v.id,frozen,growth.choice_state(1).clock-control))
    for seat=1,4 do
        local offer=growth.choice_state(seat)
        if offer.active and offer.reward_id and not offer.submitted then
            assert(growth.submit(seat,ctx.round(),offer.batch_id,offer.reward_id,offer.choices[1].id,'local_test'))
        end
    end
    tick_at(v.born+9)
    check('area_no_per_frame_damage',v.pulse==0 and hp(enemy)==e0 and hp(mate)==f0)
    tick_at(v.born+10)
    check('area_vortex_first_pulse',v.pulse==1 and near(e0-hp(enemy),v.damage) and near(t0-hp(statue),v.damage)
        and near(f0-hp(mate),v.damage*.1) and hp(hero)==h0,('id=%d seal=%d hp=%.2f'):format(v.id,statue.id,hp(statue)))
    place(ctx,enemy,vx+v.radius+25,vy);place(ctx,mate,vx,vy-v.radius-35)
    positions(v,'pulse2')
    tick_at(v.born+20)
    check('area_vortex_exit_and_locked_center',v.pulse==2 and v.x==vx and v.y==vy and near(e0-hp(enemy),v.damage)
        and near(f0-hp(mate),v.damage*.1) and near(t0-hp(statue),2*v.damage))
    place(ctx,enemy,vx,vy);place(ctx,mate,vx,vy+25);mate.unit:add_state('无敌')
    positions(v,'pulse3')
    tick_at(v.expires)
    check('area_vortex_reentry_and_expiry',v.ended=='expired' and #v.effects==0 and v.pulse==3 and v.hits==6
        and near(e0-hp(enemy),2*v.damage) and near(t0-hp(statue),3*v.damage)
        and near(f0-hp(mate),v.damage*.1) and hp(hero)==h0 and hp(outside)==o0,
        ('id=%d hits=%d ticks=%d'):format(v.id,v.hits,v.expires-v.born))
    mate.unit:remove_state('无敌')
    for seat=2,4 do
        local h=combat.hero(seat)
        if combat.alive(h) then place(ctx,h,-2650,550+seat*135) end
    end
    place(ctx,statue,640,300);place(ctx,outside,670,330)

    place(ctx,hero,0,0);hero.unit:set_facing(0,0)
    local orphan=assert(combat.cast_spell(hero,MARK))
    place(ctx,enemy,orphan.x,orphan.y+(orphan.trigger+orphan.radius)/2)
    local v1=assert(combat.cast_spell(hero,VORTEX,enemy))
    tick_at(v1.born+2)
    local v2=assert(combat.cast_spell(hero,VORTEX,enemy))
    before=hp(enemy)
    hero.unit:kill_by(enemy.unit)
    await(function() return hero.death_recorded end,3,'area_owner_survived_native_kill')
    combat.set_autocast(true)
    check('area_dead_owner_cannot_recast',not combat.cast_spell(hero,MARK) and not combat.cast_spell(hero,VORTEX,enemy)
        and not orphan.ended and not v1.ended and not v2.ended)
    tick_at(v1.born+10)
    check('area_independent_pulse_clocks',v1.pulse==1 and v2.pulse==0 and not orphan.ended
        and near(before-hp(enemy),v1.damage),('first=%d second=%d'):format(v1.id,v2.id))
    tick_at(orphan.expires)
    combat.set_autocast(false)
    check('area_orphans_finish_without_new_casts',not combat.alive(hero) and orphan.ended=='timeout' and orphan.pulse==1
        and v1.ended=='expired' and v2.ended=='expired' and v1.pulse==3 and v2.pulse==3
        and near(before-hp(enemy),orphan.damage+3*v1.damage+3*v2.damage) and #area.instances()==0,
        ('mark=%d first=%d second=%d enemy=%d loss=%.2f'):format(orphan.id,v1.id,v2.id,enemy.id,before-hp(enemy)))
    assert(combat.revive(hero,ctx.point(0,0)))
    if spare then
        own(spare,MARK);own(spare,VORTEX)
        place(ctx,spare,220,0)
        local limbo=assert(combat.cast_spell(spare,MARK))
        local lost=assert(combat.cast_spell(spare,VORTEX,enemy))
        assert(combat.leave_seat(spare.id,'area_fixture_leave'))
        wait(1)
        combat.set_autocast(true)
        -- Keep P1's ordinary casts from confusing the departed owner's ledger.
        local owner_credit=spare.area_credit[MARK] or 0
        wait(35)
        combat.set_autocast(false)
        check('area_departed_owner_rejected',limbo.ended=='left' and lost.ended=='left' and limbo.pulse==0 and lost.pulse==0
            and not combat.cast_spell(spare,MARK) and not combat.cast_spell(spare,VORTEX,enemy)
            and (spare.area_credit[MARK] or 0)==owner_credit,
            ('seat=%d mark=%d vortex=%d'):format(spare.id,limbo.id,lost.id))
        combat.remove(spare,'area_fixture_done')
    end
    combat.remove(statue,'area_fixture_done');combat.remove(enemy,'area_fixture_done');combat.remove(outside,'area_fixture_done')
    await(function() return #area.instances()==0 and area.fx_count()==0 end,100,'area_effects_not_retired')
    check('area_all_native_effects_retired',ctx.training.phase()=='battle' and area.fx_count()==0)
end
return Check
