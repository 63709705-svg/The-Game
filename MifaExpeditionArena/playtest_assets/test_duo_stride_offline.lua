local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Stride=require 'mifa_duo_stride'
local Road=require 'mifa_road'
local function room(count)
    local f=fixture(false,5000)
    local s=Stride.new(f.world,f.c)
    local heroes,notices={},{}
    local reads,writes=0,0
    for seat=1,count do
        local h=f:hero(seat,seat*500,0)
        local u=h.unit
        u:set_attr('移动速度',200,'基础')
        u.get_id=function()return seat end
        local get,add=u.get_point,u.add_attr
        function u:get_point() reads=reads+1;return get(self) end
        function u:add_attr(k,v,layer)
            if k=='移动速度' then writes=writes+1 end
            return add(self,k,v,layer)
        end
        heroes[seat]=h
    end
    f.world.on_partner_sprint=function(a,b) notices[#notices+1]={a,b} end
    f.world.on_hero_left=function(id)s.release(heroes[id],'left') end
    local function move(seat,x,y) heroes[seat].unit.p=point(x,y or 0) end
    local function owns(seat) heroes[seat].build.relics={RL_017=true} end
    local function step(t,road)
        f.t=t
        if road then road.step() end
        s.step()
    end
    local function speed(seat) return heroes[seat].unit:get_attr('移动速度') end
    return f,s,heroes,notices,move,owns,step,speed,function()return reads,writes end
end

local f,s,h,notes,move,owns,step,speed,traffic=room(2)
for t=1,40 do step(t) end
local reads,writes=traffic()
assert(reads==0 and writes==0)
move(1,0);move(2,120);owns(1);step(41)
assert(#notes==0,'ownership acquired during contact is not a contact edge')
move(2,121);step(42);move(2,120);step(43)
assert(#notes==1 and speed(1)==250 and speed(2)==250 and s.state(1).expires==143 and s.state(1).ready_at==243)
s.release({id=1},'stale_actor')
assert(speed(1)==250 and s.state(1).expires==143)
local _,initial_writes=traffic()
assert(initial_writes==2)
for _=1,200 do s.step() end
local _,after_pause=traffic()
assert(speed(1)==250 and s.state(1).expires==143 and after_pause==initial_writes)
for t=44,142 do step(t) end
assert(speed(1)==250 and speed(2)==250)
step(143);assert(speed(1)==200 and speed(2)==200)
move(2,121);step(241);move(2,120);step(242);step(243)
assert(#notes==1 and speed(1)==200)
move(2,121);step(244);move(2,120);step(245);assert(#notes==2 and s.state(1).ready_at==445)
assert(f.c.leave_seat(2,'native_leave'))
assert(speed(2)==200 and speed(1)==250)
step(345);assert(speed(1)==200)
print('PASS 120/121cm, first edge T43, +25% through T142, expired T143, locked through T242, continuous contact ignored, next edge T245; pause and departure')

local function surface(want)
    for x=-3900,3900,100 do
        for y=-3900,3900,100 do
            if Road.contains(x,y)==want and Road.contains(x+120,y)==want and Road.contains(x+121,y)==want then return x,y end
        end
    end
    error('missing road test sites')
end
f,s,h,notes,move,owns,step,speed=room(2)
local road=Road.new(f.world,f.c)
local x,y=surface(false)
local rx,ry=surface(true)
move(1,x,y);move(2,x+121,y);owns(1);step(1,road)
assert(f.c.apply_upgrade(h[1],'UG_005',1) and speed(1)==216)
move(2,x+120,y);step(2,road)
assert(speed(1)==270 and speed(2)==250)
move(1,rx,ry);move(2,rx+120,ry);step(3,road)
assert(road.state(1).bonus==50 and speed(1)==332.5 and speed(2)==312.5)
move(1,x,y);move(2,x+120,y);step(4,road)
for t=5,24 do step(t,road) end
assert(road.state(1).bonus==0 and speed(1)==270 and speed(2)==250)
-- An unrelated slow enters and leaves without either modifier erasing the other one.
h[2].unit:add_attr('移动速度',-20,'增益');step(25,road);assert(speed(2)==225)
s.release(h[1],'death');assert(speed(1)==216 and speed(2)==225)
assert(f.c.set_ghost(h[1],true));step(26,road)
assert(speed(1)==216 and s.state(1).ready_at==202)
h[2].unit:add_attr('移动速度',20,'增益');step(27,road)
assert(speed(2)==250)
s.clear('round_ended');assert(speed(1)==216 and speed(2)==200 and s.state(1).ready_at==0)
print('PASS real card/road +25%: 216→270, entering road 266→332.5, road linger expired at 24; slow, ghost, round end remove only their own deltas')

f,s,h,notes,move,owns,step,speed=room(4)
owns(1);owns(2);owns(3)
move(1,0);move(2,300);move(3,900);move(4,1500);step(1)
move(2,100);step(2)
assert(#notes==1 and notes[1][1]==1 and notes[1][2]==2 and s.state(1).ready_at==202 and s.state(2).ready_at==202)
move(3,220);step(3)
assert(#notes==2 and notes[2][1]==3 and notes[2][2]==2)
assert(speed(1)==250 and speed(2)==250 and speed(3)==250 and speed(4)==200)
assert(s.state(2).expires==103 and s.state(3).ready_at==203)
step(102);assert(speed(1)==200 and speed(2)==250 and speed(3)==250)
step(103);assert(speed(2)==200 and speed(3)==200)
s.clear('reset');assert(s.state(1).ready_at==0 and s.state(3).bonus==0)
print('PASS dual owners spent one contact, third owner extended only shared target, no stacking on any seat; old effects and cooldowns cleared')

f,s,h,notes,move,owns,step,speed=room(2)
owns(2);move(1,0);move(2,121);step(1)
move(2,120);step(2)
assert(#notes==1 and notes[1][1]==2 and notes[1][2]==1)
move(2,121);step(201);move(2,120);step(202)
assert(#notes==2 and s.state(2).ready_at==402 and s.state(1).ready_at==0)
s.clear('reset')
f.r=f.r+1
local growth=require('mifa_progression').new(f.world,f.c,{})
growth.reset()
move(2,121);step(1);move(2,120);step(2)
assert(#notes==2 and speed(1)==200 and speed(2)==200 and not h[2].build.relics)
print('PASS seat two alone owns: re-enter exactly at T+200 succeeds; production round reset removes owned relic and old cooldowns')

f,s,h,notes,move,owns,step,speed=room(2)
local function noop() end
y3.ctimer={loop=noop};y3.config={sync={}};y3.point={create=point};y3.sync={onSync=noop}
local movement=require('mifa_movement').new{hero=function(id)return h[id].unit end,
    test=true,mode=function()return 'manual' end,roster=function()return {1,2} end,
    round=f.world.round,tick=f.world.tick,record=f.world.record}
for seat,hero in ipairs(h) do
    hero.player.get_id=function()return seat end
    function hero.unit:move_to_pos(target) self.order=target end
    function hero.unit:stop() self.order=nil end
end
for _=1,10 do assert(f.c.apply_upgrade(h[2],'UG_005',1)) end
local function measure(seq,expected_distance,lookahead)
    local starts={}
    for seat,hero in ipairs(h) do
        starts[seat]=hero.unit.p:get_x()
        movement.apply_intent(hero.player,{round=f.r,seq=seq,mask=8,heading=0,source='injected'})
        assert(math.abs(hero.unit.order:get_x()-starts[seat]-lookahead[seat])<.001)
    end
    for _=1,20 do
        step(f.t+1);movement.step()
        for seat,hero in ipairs(h) do
            local u=hero.unit
            u.p=point(math.min(u.order:get_x(),u.p:get_x()+speed(seat)/20),u.p:get_y())
        end
    end
    for seat,hero in ipairs(h) do
        assert(math.abs(hero.unit.p:get_x()-starts[seat]-expected_distance[seat])<.001)
        movement.apply_intent(hero.player,{round=f.r,seq=seq+1,mask=0,heading=0,source='injected'})
        assert(not hero.unit.order)
    end
end
measure(1,{200,360},{96,96})
owns(1);move(1,0);move(2,121);step(f.t+1);move(2,120);step(f.t+1)
measure(3,{250,450},{96,135})
print('PASS normal WASD command driver on unobstructed lane: 20 ticks measured 200/360 before, 250/450 during; targets 96/96 then 96/135 cm')
