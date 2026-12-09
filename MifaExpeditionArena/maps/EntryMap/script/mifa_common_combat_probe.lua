-- Native solo acceptance. Selects repeatable Y3 random streams only in this fixture.
local Build=require 'mifa_spell_build'
local Probe={}
local function near(a,b,e) return math.abs(a-b)<(e or .025) end
local function position(u)
    local p=u:get_point()
    return p:get_x(),p:get_y()
end

local seeds={}
local function set_roll(wanted)
    if not seeds[wanted] then
        for n=1,4096 do
            local seed=20261203+n*7919
            y3.game.set_random_seed(seed)
            if GameAPI.get_random_int(1,100)==wanted then seeds[wanted]=seed;break end
        end
    end
    y3.game.set_random_seed(assert(seeds[wanted],'Y3 RNG stream for roll '..wanted))
end

function Probe.new(ctx,wait,await,spawn)
    local api,c={},ctx.combat
    local base_walk,last_critical_ratio
    local function walk(u)
        u:stop()
        u:set_point(ctx.point(1000,-350),false)
        wait(23) -- Outside the stone road, including the 20-tick linger.
        u:set_facing(0,0)
        local speed=u:get_attr('移动速度')
        u:move_to_pos(ctx.point(1800,-350))
        wait(5)
        local x,y=position(u)
        local tick=ctx.tick()
        await(function()return ctx.tick()>=tick+40 end,50,'walking sample')
        local nx,ny=position(u)
        local distance=math.sqrt((nx-x)^2+(ny-y)^2)
        u:stop()
        u:set_point(ctx.point(0,0),false)
        return {distance=distance,ticks=ctx.tick()-tick,speed=speed}
    end
    function api.prime()
        last_critical_ratio=nil
        base_walk=walk(assert(c.hero(1)).unit)
        assert(base_walk.distance>300,'missing unmodified walk')
    end
    function api.before(id,card)
        local h=assert(c.hero(1))
        return {bonus=Build.effective_bonus(h.build,id),hp=h.unit:get_hp(),maximum=h.unit:get_attr('最大生命'),
            base_speed=h.unit:get_attr('移动速度','基础')}
    end
    local function melee(h,roll)
        local e=spawn(70,0,'EN_001',1200)
        local saved=y3.math.get_random_seed()
        if roll then set_roll(roll) end
        local before=h.unit:get_hp()
        local ok,reason,key=c.melee(e,h,40,112)
        assert(ok,reason)
        local loss=before-h.unit:get_hp()
        if roll then y3.game.set_random_seed(saved) end
        c.remove(e,'probe_melee_finished')
        return loss,reason,key
    end
    local function cast(h,roll)
        local e=spawn(70,0,'EN_001',1200)
        local saved=y3.math.get_random_seed()
        local shot=assert(c.cast(h,e),'ordinary starter projectile')
        set_roll(roll)
        await(function()return e.hits>0 end,12,'native spell contact')
        local loss=1200-e.unit:get_hp()
        y3.game.set_random_seed(saved)
        c.remove(e,'probe_cast_finished')
        return loss,shot.damage,shot.key
    end
    function api.after(id,card,baseline)
        local h=assert(c.hero(1))
        local u=h.unit
        local increment=card.after-card.before
        local bonus=Build.effective_bonus(h.build,id)
        assert(near(bonus-baseline.bonus,increment),'card and awarded increment disagree '..id)
        local detail
        if id=='UG_001' then
            local hp,maximum=u:get_hp(),u:get_attr('最大生命')
            assert(near(maximum-baseline.maximum,increment) and near(hp-baseline.hp,increment),'native maximum/current HP')
            detail=('max_before=%g max_after=%g hp_before=%g hp_after=%g'):format(baseline.maximum,maximum,baseline.hp,hp)
        elseif id=='UG_002' then
            u:set_hp(20)
            local from=ctx.tick()
            await(function() return ctx.tick()>=from+20 end,30,'one active second of regen')
            local hp=u:get_hp()
            assert(ctx.tick()==from+20 and near(hp-20,bonus),'native one-second regen '..hp)
            detail=('hp_before=20 hp_after=%g active_ticks=%d'):format(hp,ctx.tick()-from)
        elseif id=='UG_003' then
            u:set_hp(u:get_attr('最大生命'))
            local loss,reason,key=melee(h,100)
            local expected=40*.99^bonus
            assert(reason=='applied' and near(loss,expected),'armored damage '..loss..' expected '..expected)
            detail=('raw_hit=40 expected_loss=%.5f native_loss=%.5f hit=%s'):format(expected,loss,key)
        elseif id=='UG_004' then
            u:set_hp(u:get_attr('最大生命'))
            local evaded,miss,first=melee(h,bonus)
            local loss,hit,second=melee(h,bonus+1)
            assert(miss=='dodged' and evaded==0 and hit=='applied' and near(loss,40*.99^Build.bonus(h.build,'UG_003')),
                'dodge threshold '..miss..'/'..hit)
            detail=('roll_in=%d loss_in=%.5f roll_out=%d loss_out=%.5f hits=%s,%s'):format(bonus,evaded,bonus+1,loss,first,second)
        elseif id=='UG_005' then
            local now=walk(u)
            local measured=(now.distance/now.ticks)/(base_walk.distance/base_walk.ticks)
            local expected=(100+bonus)/100
            assert(near(now.speed,baseline.base_speed*expected) and near(measured,expected,.045),
                ('native movement ratio %.4f expected %.4f speed %.2f'):format(measured,expected,now.speed))
            detail=('base_speed=%g native_speed=%g walk_before=%.4f walk_after=%.4f ticks=%d,%d ratio=%.5f')
                :format(base_walk.speed,now.speed,base_walk.distance,now.distance,base_walk.ticks,now.ticks,measured)
        elseif id=='UG_009' then
            local critical,base,key=cast(h,bonus)
            local normal,noncrit_base,normal_key=cast(h,bonus+1)
            last_critical_ratio=critical/base
            assert(near(critical,base*(150+Build.bonus(h.build,'UG_010'))/100) and near(normal,noncrit_base),
                ('crit threshold %d critical=%.3f base=%.3f normal=%.3f'):format(bonus,critical,base,normal))
            detail=('roll_in=%d damage_in=%.3f roll_out=%d damage_out=%.3f base=%.3f hits=%s,%s')
                :format(bonus,critical,bonus+1,normal,base,key,normal_key)
        elseif id=='UG_010' then
            assert(last_critical_ratio and Build.bonus(h.build,'UG_009')>0,'measure Precision before crit damage in same round')
            local critical,base,key=cast(h,1)
            local ratio=critical/base
            assert(near(critical,base*(150+bonus)/100) and near((ratio-last_critical_ratio)*100,increment,.15),
                ('amplified critical damage %.3f / %.3f'):format(critical,base))
            detail=('mult_before=%.5f mult_after=%.5f roll=1 base=%.3f actual=%.3f hit=%s')
                :format(last_critical_ratio,ratio,base,critical,key)
            last_critical_ratio=ratio
        else error('unexpected combat upgrade '..tostring(id)) end
        ctx.record('COMMON_EFFECT',('option=%s before=%g after=%g %s'):format(id,card.before,card.after,detail))
        return true
    end
    return api
end
return Probe
