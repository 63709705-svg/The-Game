-- The room supplies SDK units and clock. Target selection, collision, life, HP and teardown use production Lua.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function room()
    local f=fixture(true)
    f.c.set_autocast(false)
    return f,f.c,f:hero(1)
end
local function ids(values)
    local out={}
    for i,v in ipairs(values) do out[i]=tostring(v.id) end
    return table.concat(out,',')
end
local function ranked_ids(values)
    local out={}
    for i,v in ipairs(values) do out[i]=v.actor end
    return ids(out)
end

do
    local f,c,owner=room()
    local a,b,near=f:enemy(300,400,1000),f:enemy(-300,400,1000),f:enemy(0,-200,250)
    local protected=f:enemy(5,0,2000)
    protected.unit.flags['无敌']=true
    local outside=f:enemy(500.25,0,2000)
    local left={protected,outside,b,a}
    local right={a,b,outside,protected}
    assert(c.nearest(owner,left,500)==a and c.nearest(owner,right,500)==a)
    assert(not c.nearest(owner,{a,b,outside},499.9))
    local distance=ranked_ids(c.ranked_spell_enemies(owner,500,false))
    local hunt=ranked_ids(c.ranked_spell_enemies(owner,500,true))
    assert(distance==ids({near,a,b}) and hunt==ids({a,b,near}))
    print(('RANK radius=500 xy=%d:(300,400),%d:(-300,400),%d:(0,-200) forward=%s reverse=%s nearest=%d distance_order=%s hp_order=%s')
        :format(a.id,b.id,near.id,ids(left),ids(right),a.id,distance,hunt))
end

do
    local f,c,owner=room()
    -- Enemy iteration precedes objective iteration. Both aim and swept contact still break ties by actor ID.
    local seal=c.register_objective(unit(180,0),'seal',80)
    local enemy=f:enemy(180,0,80)
    local shot=assert(c.cast_spell(owner,'SP_003'))
    f:step(5)
    assert(shot.target==seal and shot.hit_actor==seal and seal.id<enemy.id)
    assert(seal.unit:get_hp()==70 and enemy.unit:get_hp()==80 and #f:records('DAMAGE_APPLIED')==1)
    print(('ORB_TIE colocated=(180,0) enemy=%d objective=%d aim=%d hit=%d hp=%g,%g')
        :format(enemy.id,seal.id,shot.aim,shot.hit_actor.id,enemy.unit:get_hp(),seal.unit:get_hp()))
end

do
    local f,c,owner=room()
    local target=f:enemy(240,0,40)
    assert(c.apply_upgrade(owner,'AU_007'))
    local shot=assert(c.cast(owner,target))
    assert(c.pending_bursts()==1 and c.leave_seat(1,'native_leave') and c.pending_bursts()==0)
    assert(not c.cast(owner,target))
    f:step(24)
    assert(shot.resolved and shot.hit_actor==target and target.hits==1 and target.unit:get_hp()==30)
    assert(#f:records('CAST_COMMITTED')==1 and #c.projectiles()==0)
    print(('ORB_LEFT issued=%s aim=%d hit=%d hp=%g pending_burst=%d source_alive=%s')
        :format(shot.key,shot.aim,shot.hit_actor.id,target.unit:get_hp(),c.pending_bursts(),f:records('HIT_RESOLVED')[1].source_alive))
end

do
    local f,c,owner=room()
    local other=f:hero(2,240,12)
    local target,spare=f:enemy(240,0,10),f:enemy(380,130,80)
    local shot=assert(c.cast(owner,target))
    local finisher=assert(c.cast(other,target))
    f:step(12)
    assert(shot.cancel_reason=='target_dead' and not shot.resolved and finisher.hit_actor==target)
    assert(target.deaths==1 and target.hits==1 and spare.hits==0 and spare.unit:get_hp()==80)
    print(('ORB_LOST aim=%d finisher=%d reason=%s target_hp=%g spare=%d spare_hp=%g')
        :format(shot.aim,finisher.source.id,shot.cancel_reason,target.unit:get_hp(),spare.id,spare.unit:get_hp()))
end

do
    local f,c,owner=room()
    local other=f:hero(2,450,40)
    local target=f:enemy(450,0,10)
    local a,b,later=f:enemy(110,0,400),f:enemy(110,0,400),f:enemy(700,0,400)
    assert(c.apply_upgrade(owner,'SP_011') and c.cast(other,target))
    local arrow=assert(c.cast_spell(owner,'SP_011',target))
    f:step(3)
    local damage=f:records('DAMAGE_APPLIED','SP_011')
    assert(target.death_recorded and #damage==2 and damage[1].target==tostring(a.id) and damage[2].target==tostring(b.id))
    assert(damage[1].tick==damage[2].tick and a.unit:get_hp()==260 and b.unit:get_hp()==260)
    assert(c.leave_seat(1,'native_leave'));f:step(12)
    assert(arrow.cancel_reason=='left' and later.unit:get_hp()==400 and later.hits==0 and #c.projectiles()==0)
    print(('ARROW aim=%d aim_hp=%g equal_x=110 hits=%s,%s tick=%d hp=%g,%g end=%s later=%d later_hp=%g')
        :format(arrow.aim,target.unit:get_hp(),damage[1].target,damage[2].target,damage[1].tick,a.unit:get_hp(),b.unit:get_hp(),arrow.cancel_reason,later.id,later.unit:get_hp()))
end

do
    local f,c,owner=room()
    local other=f:hero(2,0,350)
    local a,b=f:enemy(180,0,1000),f:enemy(0,180,1000)
    assert(c.apply_upgrade(owner,'SP_001'))
    local lock=assert(c.cast_spell(owner,'SP_001'))
    assert(lock.target==a and a.unit:get_hp()==896 and b.unit:get_hp()==1000)
    assert(c.resolve('sync04.finish_lock','spell',other,a,1000))
    assert(lock.ended=='target_dead' and not c.beam.current(owner) and not lock.fx)
    assert(not c.cast_spell(owner,'SP_001'))
    f:step(12)
    local next_lock=assert(c.cast_spell(owner,'SP_001'))
    assert(next_lock.target==b and next_lock.key~=lock.key and b.unit:get_hp()==896)
    assert(c.leave_seat(1,'native_leave'));f:step(30)
    assert(next_lock.ended=='left' and not c.beam.current(owner) and not next_lock.fx and b.hits==1)
    print(('BEAM radius=180 first=%d lock=%s end=%s reacquired=%d lock=%s end=%s pulse_counts=%d,%d hp=%g,%g')
        :format(a.id,lock.key,lock.ended,b.id,next_lock.key,next_lock.ended,lock.pulses,next_lock.pulses,a.unit:get_hp(),b.unit:get_hp()))
end

for _,reason in ipairs({'round_ended','boss_entry'}) do
    local f,c,owner=room()
    local effects={}
    local create=y3.particle.create
    y3.particle.create=function(options)
        local fx=create(options)
        effects[#effects+1]=fx
        return fx
    end
    local remote,lethal,waiting=f:enemy(0,480,80),f:enemy(45,0,10),f:enemy(-480,0,80)
    assert(c.apply_upgrade(owner,'AU_008'))
    local airborne=assert(c.cast(owner,remote))
    local trigger=assert(c.cast(owner,lethal))
    local tail=assert(c.cast(owner,waiting))
    f.world.on_enemy_death=function(actor)
        assert(actor==lethal)
        if reason=='round_ended' then c.finish_round() else c.begin_boss() end
    end
    f:step(1)
    assert(trigger.resolved and airborne.cancel_reason==reason and tail.cancel_reason==reason)
    assert(#c.projectiles()==0 and remote.hits==0 and waiting.hits==0 and lethal.deaths==1)
    assert(#f:records('ORB_SPLIT')==0 and #f:records('DAMAGE_APPLIED')==1)
    for _,fx in ipairs(effects) do assert(not fx.alive,'orphaned FX after '..reason) end
    y3.particle.create=create
    print(('ENCOUNTER end=%s advanced=%s trigger=%s queued=%s hp=%g,%g,%g live_shots=0 splits=0 live_fx=0')
        :format(reason,airborne.key,trigger.key,tail.key,remote.unit:get_hp(),lethal.unit:get_hp(),waiting.unit:get_hp()))
end
do
    local f,c,owner=room()
    local old_target=f:enemy(45,0,10)
    local old_waiting=f:enemy(-280,0,80)
    local trigger=assert(c.cast(owner,old_target))
    local tail=assert(c.cast(owner,old_waiting))
    local next_owner,next_target,fresh
    local area_steps=0
    local step_area=c.area.step
    c.area.step=function()
        if f.r==2 then area_steps=area_steps+1 end
        return step_area()
    end
    f.world.on_enemy_death=function(victim)
        assert(victim==old_target)
        c.clear('reset')
        f.r,f.t=2,0
        next_owner=f:hero(1)
        next_target=f:enemy(45,0,80)
        c.set_autocast(false)
        fresh=assert(c.cast(next_owner,next_target))
    end
    f:step(1)
    assert(trigger.resolved and tail.cancel_reason=='reset' and fresh.key=='r2.s1')
    assert(#c.projectiles()==1 and c.projectiles()[1]==fresh and fresh.x==0 and next_target.hits==0 and area_steps==0)
    local applied,why=c.resolve(trigger.key,'spell',next_owner,next_target,10)
    assert(not applied and why=='stale_round')
    f:step(1)
    assert(fresh.resolved and #c.projectiles()==0 and next_target.hits==1 and next_target.unit:get_hp()==70 and area_steps==1)
    print(('ROUND_SWAP old=%s old_target=%d waiting=%s end=%s new=%s new_target=%d next_tick=%d hp=%g old_replay=%s')
        :format(trigger.key,old_target.id,tail.key,tail.cancel_reason,fresh.key,next_target.id,f.t,next_target.unit:get_hp(),why))
end
do
    local f,c,owner=room()
    local old_target=f:enemy(150,0,90)
    local fresh,next_target,closed_tick
    assert(c.apply_upgrade(owner,'SP_001'))
    c.set_autocast(true)
    f.world.on_enemy_death=function(actor)
        assert(actor==old_target and actor.last_key:match('^r1%.b%d+%.p1$'))
        closed_tick=f.t
        c.clear('reset')
        f.r,f.t=2,0
        c.set_autocast(false)
        local next_owner=f:hero(1)
        next_target=f:enemy(45,0,80)
        fresh=assert(c.cast(next_owner,next_target))
    end
    for _=1,20 do
        f:step(1)
        if fresh then break end
    end
    assert(fresh and f.t==0 and #c.projectiles()==1 and c.projectiles()[1]==fresh)
    assert(fresh.x==0 and not fresh.resolved and next_target.hits==0 and next_target.unit:get_hp()==80)
    f:step(1)
    assert(fresh.resolved and #c.projectiles()==0 and next_target.hits==1 and next_target.unit:get_hp()==70)
    print(('BEAM_ROUND_SWAP death_tick=%d old=%s new=%s new_start_x=0 new_hp_before=80 next_tick=%d hits=%d hp=%g')
        :format(closed_tick,old_target.last_key,fresh.key,f.t,next_target.hits,next_target.unit:get_hp()))
end
print('SYNC04_TARGETING PASS')
