-- Run from the project root with Lua 5.4: lua playtest_assets/check_orb_burst.lua
package.path='maps/EntryMap/script/?.lua;'..package.path
local Combat=require 'mifa_combat'
local Build=require 'mifa_spell_build'
local Growth=require 'mifa_progression'
local tick,round,events=0,1,{}
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end}
    p.handle=p
    return p
end
local function unit(x)
    local u={x=x,hp=100,exists=true,listeners={}}
    function u:get_point() return point(self.x,0) end
    function u:set_attr() end
    function u:set_hp(n) self.hp=n end
    function u:get_hp() return self.hp end
    function u:is_exist() return self.exists end
    function u:is_alive() return self.hp>0 end
    function u:has_state() return false end
    function u:is_moving() return false end
    function u:can_walk_to() return true end
    function u:stop() end
    function u:remove() self.exists=false end
    function u:kill_by() self.hp=0; self.listeners['单位-死亡']() end
    function u:reborn() self.hp=50; self.listeners['单位-复活']() end
    function u:event(name,callback)
        self.listeners[name]=callback
        return {remove=function() self.listeners[name]=nil end}
    end
    return u
end
local function record(name,details)
    local e={tick=tick}
    for k,v in details:gmatch('([%w_]+)=([^ ]+)') do e[k]=v end
    events[name]=events[name] or {}
    table.insert(events[name],e)
end
y3={game={event=function() end},player={with_local=function() end},particle={create=function(data)
    return {resource=data.type,remove=function(self) self.removed=true end,set_point=function() end}
end}}
local world={round=function() return round end,tick=function() return tick end,record=record,
    layout={obstacles={},contains=function() return true end},point=point,fx=134267932}
local c=Combat.new(world)
local function reset()
    c.clear(); round=round+1; tick=0; events={}; c.set_autocast(false)
    world.on_enemy_death=nil
    return c.register_hero{id=1,unit=unit(0),player={is_alive=function() return true end}}
end
local function advance(n)
    for _=1,n do tick=tick+1; c.step() end
end
local function casts() return events.CAST_COMMITTED or {} end
local function grant(h)
    local ok,change=c.apply_upgrade(h,'AU_007')
    assert(ok and change.before==1 and change.after==2 and not c.preview_upgrade(h,'AU_007'))
    assert(not c.apply_upgrade(h,'AU_007') and c.spell_stats(h).ranks.AU_007==1)
end
local function same_volley(a,b)
    assert(a.shot=='1' and b.shot=='2' and a.shots=='2' and b.shots=='2')
    assert(a.burst==b.burst and a.key~=b.key and b.tick-a.tick==3)
    assert(a.damage==b.damage and a.radius==b.radius and a.scale==b.scale and a.fx==b.fx)
end

local h=reset()
assert(Build.preview({UG_006=0,UG_007=0,UG_008=0},'AU_007').before_rank==0)
local target=c.register_enemy(unit(600),'EN_001',500)
c.set_autocast(true)
advance(20)
assert(#casts()==1 and casts()[1].shots=='1' and c.pending_bursts()==0)
grant(h)
advance(43)
assert(#casts()==5)
same_volley(casts()[2],casts()[3]); same_volley(casts()[4],casts()[5])
assert(casts()[4].tick-casts()[2].tick==20)

h=reset(); grant(h)
target=c.register_enemy(unit(480),'EN_001',100)
local first=assert(c.cast(h,target))
local growth=Growth.new(world,c)
world.on_enemy_death=growth.on_enemy_death
for i,kind in ipairs({'EN_001','EN_005'}) do
    local e=c.register_enemy(unit(0),kind,1)
    assert(c.resolve('xp'..i,'spell',h,e,1))
end
advance(2); growth.step()
assert(growth.paused() and c.pending_bursts()==1 and #casts()==1 and first.x==120)
for _=1,39 do growth.control_step() end
assert(growth.paused() and #casts()==1 and first.x==120)
local offer=growth.choice_state(1)
assert(growth.submit(1,round,offer.batch_id,offer.reward_id,'UG_006','ui'))
assert(not growth.paused() and c.spell_stats(h).damage==11)
advance(1); same_volley(casts()[1],casts()[2])
advance(10)
assert(target.unit:get_hp()==80 and target.hits==2 and #c.projectiles()==0)
assert(#events.DAMAGE_APPLIED==4 and c.pending_bursts()==0)

h=reset(); grant(h)
local close=c.register_enemy(unit(30),'EN_001',10)
local seal=c.register_objective(unit(250),'OB_009',50)
assert(c.cast(h).target==close)
advance(7)
same_volley(casts()[1],casts()[2])
assert(casts()[2].target==tostring(seal.id) and seal.unit:get_hp()==40)

h=reset(); grant(h)
target=c.register_enemy(unit(540),'EN_001',30)
first=assert(c.cast(h)); advance(1); h.unit:kill_by()
assert(c.pending_bursts()==0 and not c.cast(h) and #c.projectiles()==1)
advance(9)
assert(first.resolved and target.unit:get_hp()==20 and #casts()==1 and events.BURST_CANCEL[1].reason=='source_dead')
assert(c.revive(h,point(0,0)) and c.spell_stats(h).burst_count==2)

first=assert(c.cast(h)); h.unit:kill_by(); assert(c.revive(h,point(0,0)))
advance(3)
assert(#casts()==2 and c.pending_bursts()==0)
local ended=assert(c.cast(h))
c.finish_round(); advance(4)
assert(events.BURST_CANCEL[#events.BURST_CANCEL].reason=='round_ended' and #casts()==3)
assert(ended.cancel_reason=='round_ended' and not c.cast(h))
h=reset()
assert(c.spell_stats(h).burst_count==1 and c.pending_bursts()==0 and #c.projectiles()==0)
grant(h); target=c.register_enemy(unit(500),'EN_001',100)
first=assert(c.cast(h)); assert(c.leave_seat(1,'fixture'))
advance(12)
assert(first.resolved and #casts()==1 and events.BURST_CANCEL[1].reason=='left')

h=reset(); grant(h); target=c.register_enemy(unit(30),'EN_001',10)
assert(c.cast(h)); advance(4)
assert(#casts()==1 and events.BURST_CANCEL[1].reason=='no_target' and c.pending_bursts()==0)
h=reset(); grant(h); target=c.register_enemy(unit(500),'EN_001',100)
assert(c.cast(h)); c.clear()
assert(c.pending_bursts()==0 and #c.projectiles()==0 and events.BURST_CANCEL[1].reason=='reset')
print('PASS AU_007: automatic cadence, unique damage, cap, paused choice, snapshot, retarget, death, revival, departure, finish and restart')

-- Simulate the native setter rounding a positive Lua remainder to zero.
h=reset()
local ally=c.register_hero{id=2,unit=unit(120),player=h.player}
target=c.register_enemy(unit(500),'EN_001',50)
ally.unit.hp=1+1e-8
function ally.unit:set_hp(value)
    self.hp=value<1e-5 and 0 or value
    if self.hp==0 then self.listeners['单位-死亡']() end
end
local lethal=assert(c.cast(h,target))
advance(3)
assert(lethal.hit_actor==ally and #events.UNIT_DIED==1)
local death=events.UNIT_DIED[1]
assert(death.key==lethal.key and death.kind=='spell' and death.source=='1' and death.target=='2')
assert(events.DAMAGE_APPLIED[1].actual=='0.00' and events.FRIENDLY_FIRE[1].key==lethal.key)
ally.unit.listeners['单位-死亡']()
assert(ally.deaths==1 and #events.UNIT_DIED==1)
assert(c.revive(ally,point(120,0)))
local ordinary=assert(c.cast(h,target)); advance(3)
assert(ordinary.hit_actor==ally and c.alive(ally) and ally.unit:get_hp()==49 and not ally.last_key)
ally.unit:kill_by()
death=events.UNIT_DIED[2]
assert(ally.deaths==2 and death.key=='native' and death.kind=='native' and death.source=='0')
assert(c.resolve('nonlethal','spell',h,target,10) and target.unit:get_hp()==40 and not target.last_key)
target.unit.hp=0
target.unit.listeners['单位-死亡'](nil,{source_unit=ally.unit})
death=events.UNIT_DIED[3]
assert(target.deaths==1 and death.key=='native' and death.kind=='native' and death.source=='2')
print('PASS native rounded lethal hit attribution, delayed duplicate death, later independent native kill and external killer identity')
