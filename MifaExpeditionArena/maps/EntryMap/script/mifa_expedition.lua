-- MP_001 regular waves, scheduled on the 20 Hz combat clock.
local Expedition={limit=9600,seal_start=3000,seal_deadline=4800,spores_start=6000,spores_deadline=7800,
    rite_start=8000,rite_deadline=9200,seal_release={kind='EN_001',count=1}}
local stages={
    {at=0,    name='opening', interval=18, cap=12, floor=8,  pack=3, ranged=0,  ranged_cap=0},
    {at=2400, name='seal',    interval=16, cap=18, floor=14, pack=4, ranged=8,  ranged_cap=2},
    {at=4800, name='mixed',   interval=14, cap=25, floor=19, pack=5, ranged=12, ranged_cap=3},
    {at=7200, name='build',   interval=12, cap=32, floor=25, pack=6, ranged=16, ranged_cap=4},
}

function Expedition.new(world,combat)
    local api={limit=Expedition.limit,seal_start=Expedition.seal_start,seal_deadline=Expedition.seal_deadline,
        spores_start=Expedition.spores_start,spores_deadline=Expedition.spores_deadline,
        rite_start=Expedition.rite_start,rite_deadline=Expedition.rite_deadline,seal_release=Expedition.seal_release}
    local stage,next_tick,credit,last=0,10,0,nil
    local pack_slot,anchor=0,nil
    local function index(tick)
        return math.min(4,tick//2400+1)
    end
    function api.population()
        local online,living=0,0
        for id=1,4 do
            local h=combat.hero(id)
            if h and not h.departed and h.player:is_alive() then
                online=online+1
                if combat.alive(h) then living=living+1 end
            end
        end
        return online,living
    end
    function api.living_heroes()
        local list={}
        for id=1,4 do
            local h=combat.hero(id)
            if combat.alive(h) then list[#list+1]=h end
        end
        return list
    end
    function api.parameters(tick)
        local s=stages[index(tick)]
        local online,living=api.population()
        local extra_online,extra_alive=math.max(0,online-1),math.max(0,living-1)
        local weight=s.ranged==0 and 0 or s.ranged+2*extra_online+extra_alive
        return {stage=index(tick),name=s.name,online=online,living=living,
            interval=s.interval-extra_online-extra_alive,cap=s.cap+extra_online+2*extra_alive,
            floor=s.floor+extra_alive,pack=s.pack,
            ranged=weight,melee=100-weight,ranged_cap=s.ranged==0 and 0 or s.ranged_cap+extra_alive}
    end
    function api.step(tick)
        if tick>=api.limit then return end
        local i=index(tick)
        if i==stage then return end
        stage=i
        pack_slot,anchor=0,nil
        local config=api.parameters(tick)
        credit=100-config.ranged
        if config.ranged==0 then credit=0 end
        if i>1 then next_tick=tick end
        world.record('EXPEDITION_STAGE',('stage=%d name=%s from=%d until_tick=%d director=groups ranged_limit=1 shared_volley=1')
            :format(i,config.name,stages[i].at,i*2400))
    end
    function api.decision(tick,population,ranged_alive,sentry_alive)
        if tick>=api.limit or tick<next_tick then return nil end
        local d=api.parameters(tick)
        -- Refill an emptied field in staggered slots. Skipped slots never accumulate.
        local gap=population<d.floor and math.ceil(d.interval/3) or d.interval
        next_tick=tick+gap
        d.tick,d.next_tick=tick,next_tick
        d.pack_slot,d.anchor=pack_slot+1,anchor
        -- Back-line enemies survive longer; spawn weight alone cannot limit concurrent firing lanes.
        d.ranged_alive=ranged_alive
        d.sentry_alive=sentry_alive or 0
        d.kind='EN_001'
        if credit+d.ranged>=100 and ranged_alive<d.ranged_cap then
            d.kind=d.stage>=3 and d.sentry_alive==0 and 'EN_012' or 'EN_005'
        end
        last=d
        return d
    end
    function api.accept(d)
        -- A full arena or an unreachable spawn does not spend a weighted spawn slot.
        credit=(credit+d.ranged)%100
        pack_slot=d.pack_slot%d.pack
        anchor=pack_slot>0 and d.entry_index or nil
    end
    function api.state()
        local tick=world.tick()
        return {stage=stage,boss=tick>=api.limit,next_tick=next_tick,last=last,limit=api.limit}
    end
    function api.reset() stage,next_tick,credit,last,pack_slot,anchor=0,10,0,nil,0,nil end
    return api
end
return Expedition
