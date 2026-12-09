-- Each seat uses the same shooting lane, target and road-free walking segment.
local Probe={}
local Build=require 'mifa_spell_build'

function Probe.new(ctx,wait,await,spawn)
    local c=ctx.combat
    local api={}
    local base_damage,base_speed,base_distance={},{},{}
    local function place(unit,x,y)
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function park(seat)
        place(c.hero(seat).unit,-400-seat*180,-150)
    end
    local function sample_each(sample)
        local previous={}
        for seat=1,ctx.expected_players do
            local unit=assert(c.hero(seat)).unit
            previous[seat]=unit:get_point()
            park(seat)
        end
        for seat=1,ctx.expected_players do
            sample(seat,c.hero(seat))
            park(seat)
        end
        for seat,pos in ipairs(previous) do
            place(c.hero(seat).unit,pos:get_x(),pos:get_y())
        end
    end
    local function damage(phase,owner,delta)
        sample_each(function(seat,hero)
            local bonus=seat==owner and delta or 0
            assert(hero.build.starter_spell=='SP_003' and Build.spell_level(hero.build,'SP_003')==1,
                'damage control requires rank-one starter orb for seat '..seat)
            assert(Build.bonus(hero.build,'UG_006')==bonus and Build.bonus(hero.build,'UG_009')==0,
                'unexpected damage or critical chance for seat '..seat)
            place(hero.unit,0,0)
            local target=spawn(70,0,'EN_001',1200)
            local before=target.unit:get_hp()
            local shot=assert(c.cast_spell(hero,'SP_003',target),'no starter orb for seat '..seat)
            await(function()return target.hits==1 end,18,'starter orb did not hit target for seat '..seat)
            local after=target.unit:get_hp()
            local loss=before-after
            if phase=='before' then base_damage[seat]=loss end
            local base=base_damage[seat]
            local expected=base*(100+bonus)/100
            ctx.record('COMMONPARTY_DAMAGE',('phase=%s seat=%d owner=%d bonus=%g base_loss=%.6f native_loss=%.6f hp_before=%.6f hp_after=%.6f spell=%s hit=%s target=%d')
                :format(phase,seat,owner,bonus,base,loss,before,after,shot.spell,shot.key,target.id))
            assert(base>0 and math.abs(base-base_damage[1])<.02 and math.abs(loss-expected)<.02,
                ('damage seat %d expected %.5f got %.5f'):format(seat,expected,loss))
            c.remove(target,'party_damage_probe')
        end)
    end
    local function speed(phase,owner,delta)
        sample_each(function(seat,hero)
            local bonus=seat==owner and delta or 0
            assert(Build.bonus(hero.build,'UG_005')==bonus,'unexpected move card for seat '..seat)
            local unit=hero.unit
            place(unit,1000,-350)
            wait(23) -- Let the previous stone-road speed bonus expire.
            unit:set_facing(0,0)
            local speed=unit:get_attr('移动速度')
            unit:move_to_pos(ctx.point(1800,-350))
            wait(5)
            local start=unit:get_point()
            local from=ctx.tick()
            await(function()return ctx.tick()>=from+40 end,50,'unpaused movement interval')
            local ticks=ctx.tick()-from
            local last=unit:get_point()
            local dx,dy=last:get_x()-start:get_x(),last:get_y()-start:get_y()
            local moved=math.sqrt(dx*dx+dy*dy)
            if phase=='before' then base_speed[seat],base_distance[seat]=speed,moved end
            local factor=(100+bonus)/100
            ctx.record('COMMONPARTY_SPEED',('phase=%s seat=%d owner=%d bonus=%g base_speed=%.4f native_speed=%.4f base_cm=%.4f moved_cm=%.4f ticks=%d start_tick=%d x1=%.3f y1=%.3f x2=%.3f y2=%.3f')
                :format(phase,seat,owner,bonus,base_speed[seat],speed,base_distance[seat],moved,ticks,from,
                        start:get_x(),start:get_y(),last:get_x(),last:get_y()))
            assert(ticks==40 and dx>300 and math.abs(dy)<2 and math.abs(speed-base_speed[seat]*factor)<.02
                and math.abs(moved/(speed*ticks/20)-1)<.035 and math.abs(moved/base_distance[seat]-factor)<.035,
                ('native walk seat %d, speed %.4f, moved %.4f in %d ticks'):format(seat,speed,moved,ticks))
        end)
    end
    function api.baseline()
        damage('before',0,0)
        speed('before',0,0)
    end
    function api.damage(owner,delta)
        assert(delta>0,'damage card must be selected')
        damage('after',owner,delta)
    end
    function api.speed(owner,delta)
        assert(delta>0,'move card must be selected')
        speed('after',owner,delta)
    end
    return api
end
return Probe
