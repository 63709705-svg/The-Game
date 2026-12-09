local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Rescue=require 'mifa_rescue'
local Suite=require 'mifa_rescue_power_check'
local Relics=require 'mifa_relics'
local seed=1234
y3.math={get_random_seed=function()return seed end}
y3.game.set_random_seed=function(value)seed=value end
GameAPI={get_random_int=function(low,high)
    local value=low+seed%(high-low+1)
    seed=(seed*1103515245+12345)&0x7fffffff
    return value
end}
local function body(u)
    function u:set_point(p) self.p=p end
    function u:reborn(p) self.p=p;self.hp=self:get_attr('最大生命') end
    function u:add_state(name) self.flags[name]=true end
    function u:remove_state(name) self.flags[name]=nil end
    return u
end

-- Switch the actual participants between ticks 59 and 60. The third seat
-- helps without owning the relic and cannot redeem a past rescue after acquiring it.
local f=fixture(true)
local c,w=f.c,f.world
local rescue=Rescue.new(w,c)
for seat=1,4 do body(f:hero(seat,seat==2 and 550 or 0,0).unit) end
local departing,joining,neutral,patient=c.hero(1),c.hero(2),c.hero(3),c.hero(4)
departing.build.relics={RL_011=true}
joining.build.relics={RL_011=true}
w.on_hero_death=function(h)
    h.ghost=true
    h.ghost_unit=body(unit(0,0))
end
w.on_hero_revive=function(h)rescue.on_revive(h.id);h.ghost_unit=nil end
assert(c.melee(f:enemy(20,0),patient,5000,160))
for _=1,59 do f.t=f.t+1;rescue.step() end
assert(rescue.state().targets[4].progress==59 and rescue.state().targets[4].helpers==2)
c.leave_seat(1,'native_leave')
joining.unit:set_point(point(240,0))
f.t=f.t+1;rescue.step()
local completion=f:records('RESCUE_COMPLETE')[1]
local payment=f:records('RELIC_RESCUE_POWER')
assert(completion.seats=='2,3' and completion.helpers=='2' and #payment==1 and payment[1].player=='2')
neutral.build.relics={RL_011=true}
assert(not rescue.settle_power(completion.receipt) and not neutral.build.rescue_power_stacks)
assert(not departing.build.rescue_power_stacks and not patient.build.rescue_power_stacks)
print('PASS completion tick 60: late entrant exactly 240 cm from ghost receives once, disconnected original helper and non-holder in ring receive nothing. Acquiring the relic later cannot replay that receipt.')
for count=2,3 do
    local f=fixture(true)
    local c,w=f.c,f.world
    c.set_autocast(false)
    local rescue=Rescue.new(w,c)
    for id=1,count do
        local h=f:hero(id,id*400,0)
        body(h.unit)
        if id<count then h.build.relics={RL_011=true} end
        assert(Relics.party_eligible('RL_011',2) and not Relics.party_eligible('RL_011',1))
    end
    w.on_hero_death=function(h)
        h.ghost=true
        h.ghost_unit=body(unit(0,0))
        h.ghost_unit:set_point(h.unit:get_point())
    end
    w.on_hero_revive=function(h)
        rescue.on_revive(h.id)
        h.ghost_unit:remove()
        h.ghost_unit=nil
    end
    local ctx={combat=c,rescue=rescue,growth={has_relic=function(id,key)
        local held=c.hero(id).build.relics
        return held and held[key] or false
    end},enemies={spawn=function(x,y,data)
        local foe=f:enemy(x,y,data.hp)
        body(foe.unit)
        return foe
    end},record=w.record,point=w.point}
    local function wait(n)
        for _=1,n do
            f:step(1)
            rescue.expire_shields()
            rescue.step()
        end
    end
    local function await(fn,limit,reason)
        for _=1,limit do if fn() then return end;wait(1) end
        assert(fn(),reason)
    end
    Suite.run(ctx,wait,await,function(name,ok)assert(ok,name)end,count)
    local grants=f:records('RELIC_RESCUE_POWER')
    assert(#grants==count and grants[1].stacks=='1' and grants[2].stacks=='2')
    assert(#f:records('RESCUE_INTERRUPTED')==1 and #f:records('RESCUE_COMPLETE')==2)
    for id=1,count do
        local h=c.hero(id)
        Relics.reset(h.build)
        assert(not h.build.rescue_power_stacks and c.spell_stats(h).damage==10)
    end
    assert(#f:records('AID_TEST_HIT')==count*6)
    print(('PASS %d seats: interrupted/replayed rescue gives zero, P1 starter spell hits 10/15, 11/19.8 and 12/25.2 at stacks 0/1/2. Reset removes all gains.'):format(count))
    if count==3 then
        assert(grants[3].player=='2' and grants[3].stacks=='1')
        print('PASS second holder leaves first rescue before completion, earns just one stack on joint rescue; rescued seat gains zero.')
    end
end
