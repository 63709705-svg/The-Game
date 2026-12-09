-- Synchronized native drops. Every verdict uses an automatically attracted shard and the live team ledger.
local Probe={}

function Probe.new(ctx,wait,await,spawn,drain)
    local api={}
    local growth,combat,count=ctx.growth,ctx.combat,ctx.expected_players
    local xp_owner,xp_pct
    local turn,cycle=0,0
    local carry_payouts=0

    local function place(seat,x,y)
        local unit=combat.hero(seat).unit
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function find(id)
        for _,orb in ipairs(growth.orbs()) do
            if orb.id==id then return orb end
        end
    end
    local function create(kind,killer)
        for seat=1,count do place(seat,-900,(seat-2)*160) end
        assert(not growth.paused() and #growth.orbs()==0,'pickup probe requires a drained field')
        local actor=spawn(0,0,kind,10)
        actor.unit:kill_by(combat.hero(killer).unit)
        await(function()return actor.xp_orb_id and find(actor.xp_orb_id) end,12,'missing native XP shard')
        assert(actor.last_source==killer,'native death attributed to a different player')
        local shard=assert(find(actor.xp_orb_id))
        assert(shard.source==actor.id and not shard.collector)
        return shard
    end
    local function distance(seat,orb)
        local point=combat.hero(seat).unit:get_point()
        return math.sqrt((point:get_x()-orb.x)^2+(point:get_y()-orb.y)^2)
    end
    local function collect(stage,shard,killer,expected)
        local before=growth.state()
        local collector
        await(function()
            local orb=find(shard.id)
            collector=orb and orb.collector
            return collector
        end,12,'no automatic lock '..shard.id)
        assert(collector==expected,('shard %s expected P%d, got P%d'):format(shard.id,expected,collector))
        await(function()return not find(shard.id) end,14,'native shard did not arrive')
        local after=growth.state()
        local pct=collector==xp_owner and xp_pct or 0
        local credit=before.xp_remainder+shard.amount*(100+pct)
        local gained=after.total-before.total
        assert(gained==credit//100 and after.xp_remainder==credit%100,'incorrect real team XP '..shard.id)
        if stage=='rotation' and gained>shard.amount then carry_payouts=carry_payouts+1 end
        ctx.record('PARTY_XP',('stage=%s turn=%d cycle=%d id=%s source=%d killer=%d collector=%d base=%d bonus_percent=%d gained=%d total_before=%d total_after=%d remainder_before=%d remainder_after=%d')
            :format(stage,turn,cycle,shard.id,shard.source,killer,collector,shard.amount,pct,gained,
                before.total,after.total,before.xp_remainder,after.xp_remainder))
        if growth.paused() then drain() end
        return collector
    end
    local function edges(stage,owner,percent)
        for seat=1,count do
            local killer=seat%count+1
            local orb=create('EN_001',killer)
            local radius=240*(1+(seat==owner and percent or 0)/100)
            place(seat,orb.x+radius+1,orb.y)
            wait(7)
            local outside=distance(seat,orb)
            local still=assert(find(orb.id),'outside radius was collected')
            assert(math.abs(outside-radius-1)<.005 and not still.collector,'outside radius acquired a collector')
            place(seat,orb.x+radius,orb.y)
            local inside=distance(seat,orb)
            assert(math.abs(inside-radius)<.005,'unexpected native position at pickup edge')
            local winner=collect(stage,orb,killer,seat)
            ctx.record('PARTY_RANGE',('stage=%s seat=%d id=%s radius=%.3f outside=%.3f inside=%.3f collector=%d')
                :format(stage,seat,orb.id,radius,outside,inside,winner))
        end
    end
    local function contest(stage,a,da,b,db,winner)
        local killer=winner%count+1
        local orb=create('EN_005',killer)
        place(a,orb.x-da,orb.y)
        place(b,orb.x+db,orb.y)
        local actual_a,actual_b=distance(a,orb),distance(b,orb)
        assert(math.abs(actual_a-da)<.005 and math.abs(actual_b-db)<.005)
        collect(stage,orb,killer,winner)
        ctx.record('PARTY_CONTEST',('stage=%s id=%s a=%d b=%d distance_a=%.3f distance_b=%.3f collector=%d')
            :format(stage,orb.id,a,b,actual_a,actual_b,winner))
    end
    function api.baseline()
        edges('baseline',nil,0)
    end
    function api.after(range_owner,experience_owner,range_pct,experience_pct)
        assert(range_pct and range_pct>0 and experience_pct and experience_pct>0,'missing accepted native card values')
        xp_owner,xp_pct=experience_owner,experience_pct
        edges('edge',range_owner,range_pct)
        contest('nearest',range_owner,205,xp_owner,175,xp_owner)
        contest('tie',range_owner,180,xp_owner,180,math.min(range_owner,xp_owner))

        -- Even the lowest XP card carries a whole point after three base-six pickups.
        local cycles=math.max(2,math.ceil(100/(6*xp_pct)))
        local before=growth.state()
        for lap=1,cycles do
            cycle=lap
            for collector=1,count do
                turn=turn+1
                local killer=collector%count+1
                local orb=create('EN_005',killer)
                place(collector,orb.x+150,orb.y)
                collect('rotation',orb,killer,collector)
            end
        end
        local after=growth.state()
        local cents=(after.total-before.total)*100+after.xp_remainder-before.xp_remainder
        assert(turn==cycles*count and carry_payouts>0 and cents==cycles*6*(100*count+xp_pct),'rotation total mismatch')
        ctx.record('PARTY_XP_SUMMARY',('seats=%d cycles=%d pickups=%d base_each=6 xp_owner=%d xp_percent=%d cents=%d total_before=%d total_after=%d remainder_before=%d remainder_after=%d extra_whole_payouts=%d')
            :format(count,cycles,turn,xp_owner,xp_pct,cents,before.total,after.total,before.xp_remainder,after.xp_remainder,carry_payouts))
    end
    return api
end
return Probe
