-- Independent second battle. The enclosing scenario owns native menus and round boundaries.
local Build=require 'mifa_spell_build'
local Check={}
local ORB,MARK,VORTEX='SP_003','SP_007','SP_013'
local FIRE,ICE='EL_1','EL_4'

function Check.run(ctx,wait,await,check)
    local c,e=ctx.combat,ctx.combat.elements
    local h=assert(c.hero(1))
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    local function xy(actor)
        local p=actor.unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function park()
        for _,actor in ipairs(c.heroes()) do place(actor,-600-200*actor.id,600) end
    end
    local function spawn(x,y,hp)
        for _,q in ipairs({{x,y},{550,-370},{-420,190},{120,-600}}) do
            local a=ctx.enemies.spawn(q[1],q[2],{fixture=true,stationary=true,hp=hp or 2000})
            if a then place(a,x,y);return a end
        end
        error('element_fixture_unreachable')
    end
    local function tune(owner,spell,node,element)
        while c.spell_stats(owner,spell).spell_level<node do assert(c.apply_upgrade(owner,spell)) end
        assert(Build.attune(owner.build,spell,node,element),'invalid_fixture_attunement')
    end
    local function at(t)
        await(function() return ctx.tick()>=t end,math.max(0,t-ctx.tick())+15,'element_clock_stalled')
        assert(ctx.tick()==t,'element_clock_skipped')
    end
    local function hit(owner,target)
        local shot=assert(c.cast(owner,target),'element_orb_cast_failed')
        await(function() return shot.resolved end,30,'element_orb_missed')
        assert(shot.hit_actor==target,'unexpected_orb_contact')
        return shot
    end
    local function empty(target)
        local s=e.state(target)
        return #s.burns==0 and #s.slows==0
    end
    local function pick(items,source,spell)
        for _,s in ipairs(items) do if s.source_id==source.id and s.spell==spell then return s end end
    end
    local function witness(label,data) ctx.record('ELEMENT_MECHANICS', 'stage='..label..' '..data) end
    local function clear(...)
        for _,a in ipairs({...}) do c.remove(a,'element_fixture_done') end
    end
    local function mark_on(owner,target)
        local mark=assert(c.cast_spell(owner,MARK))
        place(target,mark.x,mark.y)
        at(mark.born+1)
        assert(mark.ended=='contact' and mark.pulse==1)
        return mark
    end
    ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false);c.set_autocast(false)
    local mate=c.hero(ctx.expected_players>1 and ctx.expected_players or 2)
    local synthetic=mate==nil
    if synthetic then
        local u=assert(y3.unit.create_unit(h.player,h.unit:get_key(),ctx.point(-600,600),0))
        u:add_state('禁止普攻');u:add_state('禁止施法')
        mate=c.register_hero({id=2,unit=u,player=h.player})
    end
    witness('begin',('owner=%d peer=%d native_clients=%d synthetic_peer=%d'):format(h.id,mate.id,ctx.expected_players,synthetic and 1 or 0))
    park();place(h,-350,0)
    local mob=spawn(330,0)
    local neutral=assert(c.cast(h,mob))
    tune(h,ORB,7,FIRE)
    await(function() return neutral.resolved end,25,'old_neutral_missed')
    check('element_airborne_neutral_snapshot',not neutral.snapshot.element1 and empty(mob)
        and mob.unit:get_hp()==1990,('key=%s target=%d'):format(neutral.key,mob.id))
    place(h,-160,75);place(mate,-160,-75);place(mob,0,0)
    tune(mate,ORB,7,FIRE)
    local first=hit(h,mob)
    local initial=assert(pick(e.state(mob).burns,h,ORB))
    local again=hit(h,mob)
    local refreshed=assert(pick(e.state(mob).burns,h,ORB))
    check('element_refresh_same_instance',first.snapshot.instance==again.snapshot.instance and initial.id==refreshed.id
        and refreshed.expires>initial.expires and initial.next_tick==refreshed.next_tick and #e.state(mob).burns==1,
        ('target=%d first=%s second=%s state=%d next=%d'):format(mob.id,first.key,again.key,initial.id,initial.next_tick))
    local peer=hit(mate,mob)
    tune(h,MARK,7,FIRE)
    park();place(h,0,0);h.unit:set_facing(0,0)
    local m=mark_on(h,mob)
    local three=e.state(mob).burns
    local peer_state,mark_state=pick(three,mate,ORB),pick(three,h,MARK)
    check('element_three_independent_burn_sources',#three==3 and peer_state and mark_state
        and peer_state.instance~=refreshed.instance and mark_state.instance~=refreshed.instance and peer_state.id~=mark_state.id,
        ('target=%d owner=%d peer=%d mark=%d peer_cast=%s'):format(mob.id,h.id,mate.id,m.id,peer.key))
    local old_hp=mob.unit:get_hp()
    local deadline=0
    for _,v in ipairs(three) do deadline=math.max(deadline,v.expires) end
    at(deadline)
    check('element_burn_expires_without_recursion',empty(mob) and mob.unit:get_hp()<old_hp,
        ('target=%d before=%.2f after=%.2f'):format(mob.id,old_hp,mob.unit:get_hp()))
    clear(mob)

    park();place(h,-360,0);place(mate,-350,300)
    local tank=spawn(0,0)
    local base=tank.unit:get_attr('移动速度')
    local function slow_sample(stage,state)
        local weak=pick(state.slows,mate,VORTEX)
        local strong=pick(state.slows,h,ORB)
        ctx.record('ELEMENT_SLOW_PROBE',('stage=%s target=%d count=%d effective=%d base=%.3f native=%.3f weak=%d weak_refreshed=%d weak_expires=%d strong=%d strong_expires=%d')
            :format(stage,tank.id,#state.slows,state.slow_percent,base,tank.unit:get_attr('移动速度'),
                weak and weak.id or 0,weak and weak.refreshed or 0,weak and weak.expires or 0,
                strong and strong.id or 0,strong and strong.expires or 0))
        return weak,strong
    end
    slow_sample('base',e.state(tank))
    tune(mate,VORTEX,7,ICE)
    local ice=assert(c.cast_spell(mate,VORTEX,tank))
    at(ice.born+10)
    local frost=e.state(tank)
    local first_weak=slow_sample('weak',frost)
    check('element_ice_alone_native_speed',#frost.slows==1 and #frost.burns==0 and frost.slow_percent==27
        and math.abs(tank.unit:get_attr('移动速度')-frost.base_speed*.73)<1,
        ('target=%d native_speed=%.3f base=%.3f'):format(tank.id,tank.unit:get_attr('移动速度'),frost.base_speed))
    tune(h,ORB,14,ICE)
    local x,y=xy(tank)
    local rx=hit(h,tank)
    local pushed=e.state(tank)
    local old_weak,strong=slow_sample('strong',pushed)
    local px,py=xy(tank)
    check('element_combo_along_direct_hit',rx.snapshot.recipe=='RX_04' and #pushed.burns==1 and #pushed.slows==2
        and pushed.slow_percent==34 and math.abs((px-x)-120)<1 and math.abs(py-y)<1,
        ('target=%d key=%s from_x=%.2f to_x=%.2f y=%.2f'):format(tank.id,rx.key,x,px,py))
    check('element_strong_overrides_existing_weak',first_weak and old_weak and strong and old_weak.id==first_weak.id
        and old_weak.expires==first_weak.expires and strong.started>old_weak.started and math.abs(pushed.speed-base*66/100)<1)
    at(ice.expires)
    local renewing=e.state(tank)
    local renewed,unchanged=slow_sample('refresh',renewing)
    check('element_strongest_slow_wins',#renewing.slows==2 and renewing.slow_percent==34
        and renewed.id==first_weak.id and renewed.refreshed==ctx.tick() and renewed.expires>strong.expires
        and unchanged.id==strong.id and unchanged.expires==strong.expires and math.abs(renewing.speed-base*66/100)<1)
    at(strong.expires)
    local back=e.state(tank)
    local surviving=slow_sample('fallback',back)
    check('element_expiring_strong_restores_weak',#back.slows==1 and back.slow_percent==27 and surviving.id==renewed.id
        and math.abs(tank.unit:get_attr('移动速度')-base*73/100)<1,
        ('target=%d native_speed=%.3f'):format(tank.id,tank.unit:get_attr('移动速度')))
    at(surviving.expires)
    local restored=e.state(tank)
    slow_sample('restored',restored)
    check('element_slow_restores_native_speed',empty(tank) and restored.slow_percent==0 and math.abs(restored.speed-base)<.01)
    clear(tank)

    local function block_test(label,ox,oy,tx,ty,reason)
        place(h,ox,oy)
        local obstacle_target=spawn(tx,ty)
        local shot=hit(h,obstacle_target)
        local k=e.state(obstacle_target).last_knock
        check(label,k and k.reason==reason and k.distance>=0 and k.distance<119
            and ctx.layout.contains(k.to_x,k.to_y,0),('target=%d key=%s reason=%s distance=%.2f')
            :format(obstacle_target.id,shot.key,k and k.reason or 'missing',k and k.distance or -1))
        clear(obstacle_target)
    end
    local rock=ctx.layout.obstacles[1]
    block_test('element_rock_truncates_push',rock.x-rock.radius-600,rock.y,
        rock.x-rock.radius-155,rock.y,'rock')
    local wall=ctx.layout.wall_probes()[1]
    block_test('element_wall_truncates_push',wall[6]-500,wall[5],wall[6]-90,wall[5],'wall')
    park();place(h,-320,0)
    local boss=spawn(0,0)
    boss.is_boss=true
    local bs=hit(h,boss)
    local bounded=e.state(boss)
    check('element_boss_policy_on_native_unit',bounded.slow_percent==15 and bounded.last_knock.reason=='boss_immune'
        and bounded.last_knock.distance==0 and #bounded.burns==1 and select(1,xy(boss))==0,
        ('target=%d native_proxy=1 key=%s speed=%.2f'):format(boss.id,bs.key,boss.unit:get_attr('移动速度')))
    clear(boss)
    place(h,0,0);place(mate,150,0)
    local far=spawn(500,0)
    local friendly=assert(c.cast(h,far))
    await(function() return friendly.resolved end,12,'element_ally_miss')
    check('element_ally_never_receives_status',friendly.hit_actor==mate and friendly.relation=='ally'
        and empty(mate) and far.hits==0,('key=%s target=%d'):format(friendly.key,mate.id))
    clear(far)
    park();place(h,0,0)
    local statue_unit=assert(y3.unit.create_unit(y3.player.get_by_id(31),201339863,ctx.point(300,0),0))
    statue_unit:add_state('禁止移动');statue_unit:add_state('禁止普攻')
    local statue=c.register_objective(statue_unit,'OB_009',200)
    local statue_hit=hit(h,statue)
    check('element_objective_no_status',empty(statue) and statue.hits==1,
        ('key=%s target=%d'):format(statue_hit.key,statue.id))
    clear(statue)

    park();place(mate,0,0)
    local anchor,left,right=spawn(210,0),spawn(475,190),spawn(475,-190)
    assert(c.apply_upgrade(mate,'AU_008'))
    local parent=assert(c.cast(mate,anchor))
    tune(mate,ORB,14,ICE)
    await(function() return parent.resolved end,10,'element_parent_missed')
    local kids={}
    for _,child in ipairs(c.projectiles()) do if child.parent==parent.id then kids[#kids+1]=child end end
    assert(#kids==2)
    await(function() return kids[1].resolved and kids[2].resolved end,22,'element_children_missed')
    check('element_split_inherits_pre_attune_snapshot',parent.snapshot.element1==FIRE and not parent.snapshot.element2
        and kids[1].snapshot==parent.snapshot and kids[2].snapshot==parent.snapshot
        and #e.state(left).burns==1 and #e.state(right).burns==1 and #e.state(left).slows==0 and #e.state(right).slows==0,
        ('parent=%s first=%s second=%s left=%d right=%d'):format(parent.key,kids[1].key,kids[2].key,left.id,right.id))
    clear(anchor,left,right)
    place(mate,-450,0);mate.unit:set_facing(0,0)
    local ground=spawn(0,0)
    local locked=assert(c.cast_spell(mate,VORTEX,ground))
    tune(mate,VORTEX,14,FIRE)
    at(locked.expires)
    check('element_zone_keeps_pre_attune_snapshot',not locked.snapshot.element2 and locked.pulse==3
        and #e.state(ground).slows==1 and #e.state(ground).burns==0)
    local current=assert(c.cast_spell(mate,VORTEX,ground))
    at(current.born+10)
    local k=e.state(ground).last_knock
    local dot=k and (k.to_x-k.from_x)*current.snapshot.facing_dx+(k.to_y-k.from_y)*current.snapshot.facing_dy or 0
    check('element_zone_center_uses_cast_facing',current.snapshot.recipe=='RX_04' and k and k.distance>119
        and dot>11900 and #e.state(ground).burns==1,('area=%d target=%d dot=%.2f'):format(current.id,ground.id,dot))
    at(current.expires)
    clear(ground)

    park();place(mate,0,0);mate.unit:set_facing(0,0)
    tune(mate,MARK,7,FIRE)
    local orphan=spawn(0,0,900)
    mark_on(mate,orphan)
    local active=e.state(orphan).burns[1]
    local hp=orphan.unit:get_hp()
    mate.unit:kill_by(orphan.unit)
    await(function() return mate.death_recorded end,4,'element_owner_did_not_die')
    at(active.next_tick)
    check('element_burn_survives_owner_death',not c.alive(mate) and orphan.unit:get_hp()<hp and e.state(orphan).burns[1].id==active.id,
        ('target=%d owner=%d state=%d'):format(orphan.id,mate.id,active.id))
    assert(c.revive(mate,ctx.point(0,0)))
    hp=orphan.unit:get_hp()
    at(active.expires)
    check('element_revive_preserves_old_status',c.alive(mate) and empty(orphan) and orphan.unit:get_hp()<hp)
    clear(orphan)
    local doomed=spawn(0,0,36)
    local finisher=mark_on(mate,doomed)
    assert(doomed.unit:get_hp()>0 and doomed.unit:get_hp()<finisher.damage/3)
    local receipt=e.state(doomed).burns[1]
    assert(c.leave_seat(mate.id,'element_fixture_leave'))
    at(receipt.next_tick)
    local expected=('r%d.e%d.p1'):format(ctx.round(),receipt.id)
    check('element_tick_kills_after_owner_left',doomed.death_recorded and doomed.last_source==mate.id
        and doomed.last_kind=='status' and doomed.last_key==expected and doomed.deaths==1 and empty(doomed),
        ('target=%d source=%d key=%s state=%d'):format(doomed.id,mate.id,expected,receipt.id))
    local safe=spawn(400,400,100)
    local replay=c.resolve(expected,'spell',h,safe,80)
    local forge=c.status_hit({source=mate,round=ctx.round(),target=safe},safe,80,expected)
    check('element_forged_or_replayed_tick_rejected',not replay and not forge and safe.unit:get_hp()==100 and safe.hits==0)
    clear(safe)
    if synthetic then c.remove(mate,'element_fixture_complete') end
    witness('end',('last_key=%s kill_source=%d target=%d'):format(expected,mate.id,doomed.id))
end
return Check
