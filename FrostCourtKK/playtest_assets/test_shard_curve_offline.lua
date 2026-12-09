-- Keep the six synchronized battle steps and verify that the visible path eases and bows.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true)
local hero=f:hero(1)
local growth=require('mifa_progression').new(f.world,f.c,{pace='tuned'})
local arrival
f.world.on_orb_remove=function(orb,why,player)
    assert(why=='pickup' and player==1 and not arrival)
    arrival=orb
end

local function sample(serial,moving)
    local shard=assert(growth.on_enemy_death({id=30+serial,team='enemy',kind='EN_001',
        round=f.r,life=1,death_recorded=true},0,0))
    local total=growth.state().total
    hero.unit.p=point(shard.x+210,shard.y)
    f.t=f.t+1
    assert(growth.try_pickup(shard.id,1))
    local x,y=shard.x,shard.y
    local speeds={}
    local peak_bend=0
    for step=1,6 do
        local target=point(shard.x+210,shard.y+(moving and step*6 or 0))
        hero.unit.p=target
        f.t=f.t+1
        growth.step()
        local current=growth.orbs()[1]
        if step<6 then
            assert(not arrival and current.collector==1 and growth.state().total==total)
        else
            assert(not current and arrival and growth.state().total==total+4)
            assert(arrival.x==target:get_x() and arrival.y==target:get_y() and not growth.try_pickup(shard.id,1))
            current=arrival
        end
        assert(current.x>x and current.x<=target:get_x())
        speeds[step]=math.sqrt((current.x-x)^2+(current.y-y)^2)
        x,y=current.x,current.y
        local line_y=shard.y+(target:get_y()-shard.y)*(x-shard.x)/210
        local bend=y-line_y
        if math.abs(bend)>math.abs(peak_bend) then peak_bend=bend end
        print(('shard=%d step=%d relative_x=%.3f relative_y=%.3f gap_to_chord_y=%.3f step_cm=%.3f')
            :format(serial,step,x-shard.x,y-shard.y,bend,speeds[step]))
    end
    assert(speeds[1]<speeds[2] and speeds[2]<speeds[3] and speeds[5]>speeds[6])
    assert(math.abs(peak_bend)>20 and math.abs(peak_bend)<50)
    arrival=nil
    return peak_bend
end

assert(sample(1,false)*sample(2,true)<0,'neighbouring drops should bend to opposite sides')
print('PASS two curved six-step pickups, moving target, eased start and arrival, one team credit per drop')
