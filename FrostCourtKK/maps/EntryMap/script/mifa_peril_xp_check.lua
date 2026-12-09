local Potions=require 'mifa_potions'
local Build=require 'mifa_spell_build'
local Check={}

local function shard_seed(face)
    for i=1,4096 do
        local seed=20261207+i*7919
        y3.game.set_random_seed(seed)
        if GameAPI.get_random_int(1,100)==face then return seed end
    end
    error('missing shard seed '..face)
end

function Check.run(ctx,wait,await,check,count,room,capture)
    local g,c=ctx.growth,ctx.combat
    local saved=y3.math.get_random_seed()
    local seeds={[15]=shard_seed(15),[16]=shard_seed(16)}
    y3.game.set_random_seed(saved)
    assert(g.has_relic(1,'RL_013') and g.has_relic(1,'RL_018'))
    if count>1 then assert(not g.has_relic(2,'RL_013')) end
    local function find(id)
        for _,orb in ipairs(g.orbs()) do if orb.id==id then return orb end end
    end
    local function sample(stage,winner,pct,expected_bp,face,in_flight)
        room.park()
        local target=room.spawn()
        room.place(target,0,0)
        local initial_seed=y3.math.get_random_seed()
        local no_potion=initial_seed
        while Potions.roll(no_potion,target.round,target.id,target.life)<=55 do no_potion=no_potion+1 end
        y3.game.set_random_seed(no_potion)
        target.unit:kill_by(c.hero(count>1 and 3-winner or winner).unit)
        await(function()return target.xp_orb_id and find(target.xp_orb_id) end,30,'peril shard '..stage)
        y3.game.set_random_seed(initial_seed)
        local orb=assert(find(target.xp_orb_id))
        wait(2)
        local h=c.hero(winner)
        local max=h.unit:get_attr('最大生命')
        for seat=1,count do
            local actor=c.hero(seat)
            local distance=stage=='nearer' and (seat==2 and 65 or 150) or 125
            room.place(actor,orb.x+(seat==2 and -distance or distance),orb.y)
            local actual=actor.unit:get_point()
            actor.unit:set_hp(actor.unit:get_attr('最大生命')*(seat==winner and (in_flight and 100 or pct) or 30)/100)
            ctx.record('PERIL_POSITION',('stage=%s shard=%s seat=%d x=%.4f y=%.4f ox=%.4f oy=%.4f hp=%.6f')
                :format(stage,orb.id,seat,actual:get_x(),actual:get_y(),orb.x,orb.y,actor.unit:get_hp()))
        end
        local before=g.state()
        local card=Build.bonus(h.build,'UG_012')
        local function request(seat,phase,wanted)
            local ok,why=g.try_pickup(orb.id,seat)
            ctx.record('PERIL_REQUEST',('stage=%s shard=%s seat=%d phase=%s ok=%d why=%s'):format(stage,orb.id,seat,phase,ok and 1 or 0,why))
            assert(why==wanted and ok==(why=='attracting'),stage..' '..phase..' '..tostring(why))
        end
        if count>1 then request(3-winner,'contest','another_collector') end
        request(winner,'claim','attracting')
        request(winner,'in_flight','in_flight')
        await(function()
            local flying=find(orb.id)
            return flying and flying.collector==winner and flying.flight_remaining==1
        end,12,'peril flight '..stage)
        if in_flight then h.unit:set_hp(max*pct/100) end
        local hp=h.unit:get_hp()
        local prior=y3.math.get_random_seed()
        y3.game.set_random_seed(seeds[face])
        ctx.record('PERIL_SAMPLE',('stage=%s shard=%s player=%d hp=%.6f max=%.6f face=%d base=%d card=%g total=%d carry=%d')
            :format(stage,orb.id,winner,hp,max,face,orb.amount,card,before.total,before.xp_remainder_bp))
        await(function()return not find(orb.id) end,20,'peril settlement '..stage)
        y3.game.set_random_seed(prior)
        local after=g.state()
        local credit=(after.total-before.total)*10000+after.xp_remainder_bp-before.xp_remainder_bp
        ctx.record('PERIL_BALANCE',('stage=%s shard=%s player=%d hp=%.6f total=%d carry=%d credit=%d')
            :format(stage,orb.id,winner,h.unit:get_hp(),after.total,after.xp_remainder_bp,credit))
        check('peril_credit_'..stage,credit==orb.amount*(10000+card*100+expected_bp))
        if capture and stage=='tie' then capture() end
        room.park()
        room.drain('peril_'..stage)
        for seat=1,count do request(seat,'settled','gone') end
    end
    sample('upper',1,60,0,16)
    sample('flight',1,40,2000,16,true)
    sample('tie',1,20,4000,15)
    sample('fraction',1,59.73,27,15)
    if count>1 then sample('nearer',2,18,0,16) end
end
return Check
