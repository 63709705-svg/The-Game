-- MP_002 exercises the production environment, including native-like motion and reset callbacks.
package.path='maps/EntryMap/script/?.lua;'..package.path
local layout=require 'mifa_frost_layout'
local Field=require 'mifa_frost_field'
local tick,round=0,1
local events,heroes,enemies,objects={},{},{},{}
local function point(x,y)return {get_x=function()return x end,get_y=function()return y end} end
y3={particle={create=function(p)
    assert(p.target and p.scale>0)
    local f={key=p.type}
    function f:remove() assert(not self.removed);self.removed=true end
    objects[#objects+1]=f;return f
end},game={set_global_weather=function()end}}
local world={layout=layout,point=point,tick=function()return tick end,round=function()return round end,
    record=function(e,s)events[#events+1]={e,s} end}
local function actor(id,team,x,y,hp,kind)
    local unit={x=x,y=y,hp=hp,max_hp=hp,base=300,bonus=17}
    function unit:get_point()return point(self.x,self.y) end
    function unit:set_point(p)self.x,self.y=p:get_x(),p:get_y() end
    function unit:get_collision_radius()return 36 end
    function unit:is_exist()return true end
    function unit:get_hp()return self.hp end
    function unit:set_hp(v)self.hp=v end
    function unit:kill_by(owner)assert(owner==nil);self.hp=0 end
    function unit:get_attr(name)if name=='最大生命' then return self.max_hp end;assert(name=='移动速度');return self.base end
    function unit:add_attr(name,delta,from)assert(name=='移动速度' and from=='增益');self.bonus=self.bonus+delta end
    return {id=id,life=1,kind=kind,team=team,unit=unit}
end
local function alive(a)return a and a.unit.hp>0 and not a.departed end
local combat={hero=function(i)return heroes[i] end,heroes=function()return heroes end,enemies=function()return enemies end,
    alive=alive,targetable=alive}
function combat.spring_hit(z,pulse,a)
    assert(world.frost_spring_open(z,pulse))
    local hp,maxhp=a.unit.hp,a.unit.max_hp
    a.unit.hp=math.max(0,hp-maxhp*Field.rules.spring_damage_pct/100)
    return true,hp,a.unit.hp,maxhp
end
local field=Field.new(world,combat)
local function step(t)tick=t;field.step(tick) end
local function put(a,x,y)a.unit.x,a.unit.y=x,y end
local function near(a,b)assert(math.abs(a-b)<.002,('%f vs %f'):format(a,b)) end
heroes[1]=actor(1,'hero',0,0,200)
heroes[2]=actor(2,'hero',0,60,140)
local h,h2=heroes[1],heroes[2]
field.start('MP_001');step(0);assert(not field.state().active and #objects==0)
field.start('MP_002');step(1);assert(field.state().view.bushes==3)
local ice,thorn,spring=layout.ice[1],layout.thorns[1],layout.springs[1]
put(h,ice.x,ice.y);step(2)
put(h,ice.x+20,ice.y);step(3)
local a=h.unit.x;assert(a>ice.x and a<ice.x+20)
step(4);assert(h.unit.x>a and h.unit.x-a<20,'released keys retain decaying ice motion')
put(h,300,150);step(5);a=h.unit.x;step(6);assert(h.unit.x==a and not field.state().players[1].ice)
put(h,thorn.x,thorn.y);step(7);near(h.unit.bonus,17-105);step(8);assert(field.state().thorns[thorn.id]==1)
put(h2,thorn.x,thorn.y);step(9);near(h.unit.bonus,17-66);near(h2.unit.bonus,17-66)
put(h2,0,0);step(10);near(h2.unit.bonus,17)
put(h2,thorn.x,thorn.y);step(11);near(h.unit.bonus,17-30)
put(h2,0,0);step(12);put(h2,thorn.x,thorn.y);step(13)
near(h.unit.bonus,17);near(h2.unit.bonus,17);assert(field.state().view.bushes==2)
step(60);assert(field.state().springs[spring.id].warning==82 and field.state().view.warnings==1)
enemies[1]=actor(20,'enemy',spring.x,spring.y,500,'EN_001')
enemies[2]=actor(21,'enemy',spring.x,spring.y,2500,'BS_002')
enemies[3]=actor(22,'enemy',spring.x+261,spring.y,500,'EN_001')
enemies[4]=actor(23,'enemy',spring.x+260,spring.y,100,'EN_001')
put(h,spring.x+20,spring.y);step(81);near(h.unit.hp,200)
step(82);near(h.unit.hp,176);near(h.unit.x,spring.x+190)
near(enemies[1].unit.hp,440);near(enemies[1].unit.x,spring.x+170)
near(enemies[2].unit.hp,2500);near(enemies[2].unit.x,spring.x)
near(enemies[3].unit.hp,500);near(enemies[4].unit.hp,88)
step(82);near(h.unit.hp,176);assert(field.state().springs[spring.id].pulses==1)
step(89);assert(field.state().view.jets==0)
step(220);assert(field.state().view.warnings>0)
field.begin_boss(221);assert(field.state().phase=='boss' and field.state().view.warnings==0)
step(242);assert(field.state().springs[spring.id].pulses==1)
step(281);step(303);assert(enemies[2].unit.hp==2500 and enemies[1].unit.hp==380)
field.reset();assert(not field.state().active and field.state().view.warnings==0 and field.state().view.jets==0)
for _,p in ipairs(objects) do assert(p.removed) end
round=2;tick=0;put(h,thorn.x,thorn.y);put(h2,0,0);field.start('MP_002');step(1)
near(h.unit.bonus,17-105);h.departed=true;step(2);near(h.unit.bonus,17)
field.reset();field.reset();for _,p in ipairs(objects) do assert(p.removed) end
print('MP_002 PASS: input inertia and rest; four shared frostthorn crossings; existing speed modifiers preserved; both spring boundary cases; HP percentage and knockback; boss immunity; phase/reset and departed-seat cleanup.')

-- Move a copy of a spring near a corner/obstacle to exercise swept, body-sized clipping.
local terrain={};for k,v in pairs(layout) do terrain[k]=v end
terrain.springs={{id='edge',x=4100,y=2700,radius=260,offset=0}}
terrain.obstacles={};require('mifa_map_layout').bind_geometry(terrain)
world.layout=terrain;tick=0;h.departed=false
put(h,4140,2700);put(h2,0,0);enemies={}
local edge_field=Field.new(world,combat);edge_field.start('MP_002')
tick=60;edge_field.step(tick);tick=82;edge_field.step(tick)
assert(h.unit.x<=4250-32-36 and h.unit.x>4140 and h.unit.hp<176)
edge_field.reset();terrain.springs[1].x=0;terrain.springs[1].y=0
terrain.obstacles={{x=240,y=0,radius=80}}
put(h,40,0);put(h2,-600,0);tick=0;edge_field.start('MP_002')
tick=60;edge_field.step(tick);tick=82;edge_field.step(tick)
assert(h.unit.x<=240-80-50-36 and h.unit.x>40)
edge_field.reset()
print('MP_002 PASS: spring push meets the wall and an obstructing rock with body + native padding.')

local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
f.world.layout=layout
local h=f:hero(1,spring.x,spring.y)
local victim=f:enemy(spring.x+10,spring.y,160)
local immune=f.c.register_boss(unit(spring.x,spring.y),2000,'BS_002')
local owner,death_count,death_message
f.world.on_enemy_death=function(a,_,_,id) owner=a.last_source;death_count=(death_count or 0)+1;death_message=id end
local open=true
f.world.frost_spring_open=function(z,p)return open and z==spring and p==1 end
assert(not f.c.spring_hit(layout.springs[2],1,h))
assert(not f.c.spring_hit(spring,2,h))
h.unit.flags['无敌']=true
assert(not f.c.spring_hit(spring,1,h));h.unit.flags['无敌']=nil
h.ghost=true;assert(not f.c.spring_hit(spring,1,h));h.ghost=nil
f.c.set_paused(true);assert(not f.c.spring_hit(spring,1,h));f.c.set_paused(false)
assert(not f.c.spring_hit(spring,1,immune))
assert(f.c.spring_hit(spring,1,h));near(h.unit.hp,88);assert(not f.c.spring_hit(spring,1,h))
victim.unit:set_hp(5);victim.last_source=h.id
assert(f.c.spring_hit(spring,1,victim));assert(victim.unit.hp==0 and owner==0 and death_count==1)
assert(victim.last_kind=='spring' and death_message and not f.c.spring_hit(spring,1,victim))
assert(#f:records('UNIT_DIED')==1 and #f:records('DAMAGE_APPLIED')==2)
open=false;assert(not f.c.spring_hit(spring,1,h))
print('MP_002 PASS: real combat neutral HP receipt; closed/duplicate pulses, pause, ghost, invulnerability and boss immune; single lethal event / drop callback, source 0.')
