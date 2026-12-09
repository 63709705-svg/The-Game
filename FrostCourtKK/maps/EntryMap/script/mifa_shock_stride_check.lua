local Check={}

local function roll_seed(face)
    for n=1,4096 do
        local seed=20261207+n*7919
        y3.game.set_random_seed(seed)
        if GameAPI.get_random_int(1,100)==face then return seed end
    end
    error('no dodge sample')
end

function Check.run(ctx,wait,await,check,count,capture)
    local c=ctx.combat
    local owner=c.hero(1)
    local saved_seed=y3.math.get_random_seed()
    local hit_seed,dodge_seed=roll_seed(100),roll_seed(1)
    y3.game.set_random_seed(saved_seed)
    local orig_rank=owner.build.UG_004
    local orig_bonus=owner.build.common_bonuses and owner.build.common_bonuses.UG_004
    assert(c.apply_upgrade(owner,'UG_004',1))
    local foe
    for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480},{-600,-450}}) do
        foe=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=300,stationary=true,fixture=true})
        if foe then break end
    end
    assert(foe)
    local hp,positions={},{}
    local function place(h,x,y)
        h.unit:stop()
        h.unit:set_point(ctx.point(x,y),false)
    end
    for seat=1,count do
        local h=c.hero(seat)
        positions[seat],hp[seat]=h.unit:get_point(),h.unit:get_hp()
        place(h,1000,seat==1 and -350 or -680)
        h.unit:set_hp(h.unit:get_attr('最大生命'))
        c.health_changed(h)
        check('shock_owner_'..seat,ctx.growth.has_relic(seat,'RL_010')==(seat==1))
    end
    wait(24)
    local function speed(h)return h.unit:get_attr('移动速度') end
    local function punch(stage,seat,dodge)
        local h=c.hero(seat)
        local p=h.unit:get_point()
        place(foe,p:get_x(),p:get_y()+80)
        local rng=y3.math.get_random_seed()
        y3.game.set_random_seed(dodge and dodge_seed or hit_seed)
        local before=h.unit:get_hp()
        local ok,reason,key=c.melee(foe,h,1,160)
        y3.game.set_random_seed(rng)
        local after=h.unit:get_hp()
        local state=c.shock_stride_state(h)
        ctx.record('SHOCK_HIT',('stage=%s seat=%d key=%s foe=%d result=%s before=%.6f after=%.6f speed=%.6f expires=%d ready=%d')
            :format(stage,seat,key,foe.id,tostring(reason),before,after,speed(h),state.expires,state.ready_at))
        check('shock_hit_'..stage,ok and reason==(dodge and 'dodged' or 'applied') and (dodge and after==before or not dodge and after<before))
        local replay,why=c.resolve(key,'melee',foe,h,1,160)
        ctx.record('SHOCK_REPLAY',('stage=%s seat=%d key=%s result=%s hp=%.6f speed=%.6f')
            :format(stage,seat,key,tostring(why),h.unit:get_hp(),speed(h)))
        check('shock_replay_'..stage,not replay and why=='duplicate' and h.unit:get_hp()==after)
        place(foe,-200,-600)
    end
    local function walk(label)
        for i=0,20 do
            local p=owner.unit:get_point()
            ctx.record('SHOCK_WALK',('stage=%s n=%d x=%.6f y=%.6f speed=%.6f road=%.6f')
                :format(label,i,p:get_x(),p:get_y(),speed(owner),ctx.road.state(owner).bonus))
            if capture and label=='boosted' and i==10 then capture() end
            if i<20 then wait(1) end
        end
    end
    local function observe(stage,expected)
        local info=c.shock_stride_state(owner)
        ctx.record('SHOCK_BOUNDARY',('stage=%s speed=%.6f bonus=%.6f ready=%d expires=%d')
            :format(stage,speed(owner),info.bonus,info.ready_at,info.expires))
        check('shock_speed_'..stage,math.abs(speed(owner)-expected)<.01)
    end
    punch('dodge',1,true)
    observe('dodge',200)
    for seat=2,count do punch('other'..seat,seat,false) end
    owner.unit:move_to_pos(ctx.point(2200,-350))
    await(function()return owner.unit:get_point():get_x()>=1040 end,30,'shock walking start')
    wait(3);walk('baseline')
    punch('start',1,false)
    local t=ctx.tick()
    local function at(offset)
        await(function()return ctx.tick()>=t+offset end,160,'shock tick '..offset)
        assert(ctx.tick()==t+offset)
    end
    observe('start',260)
    at(5);walk('boosted')
    owner.unit:stop()
    at(39);punch('last_active',1,false);observe('last_active',260)
    at(40);punch('expired',1,false);observe('expired',200)
    at(139);punch('last_cooldown',1,false);observe('last_cooldown',200)
    at(140);punch('ready',1,false);observe('ready',260)
    at(180);observe('second_expiry',200)
    owner.build.UG_004=orig_rank
    owner.build.common_bonuses.UG_004=orig_bonus
    c.remove(foe,'shock_checked')
    for seat=1,count do
        local h=c.hero(seat)
        h.unit:set_point(positions[seat],false)
        h.unit:set_hp(hp[seat])
        c.health_changed(h)
    end
end

function Check.restart(ctx,check,count)
    for seat=1,count do
        local h=ctx.combat.hero(seat)
        local s=ctx.combat.shock_stride_state(h)
        local held=ctx.growth.has_relic(seat,'RL_010')
        ctx.record('SHOCK_RESTART',('seat=%d owned=%d bonus=%.6f ready=%d expires=%d')
            :format(seat,held and 1 or 0,s.bonus,s.ready_at,s.expires))
        check('shock_reset_'..seat,not held and s.bonus==0 and s.ready_at==0 and s.expires==0)
    end
end

return Check
