local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_015'
local function scene()
    local f=fixture(true,3000)
    f.c.set_autocast(false)
    local h=f:hero(1);assert(f.c.apply_upgrade(h,SPELL))
    return f,f.c,h
end
local function move(f,h,x,y)
    h.unit.p=point(x,y);f:step(1)
end
local f,c,h=scene()
local under=f:enemy(0,0)
local road=assert(c.cast_spell(h,SPELL))
f:step(54)
assert(#road.segments==0 and road.length==0 and under.hits==0 and road.ended=='expired')
print('PASS idle source never lays a footprint or damages enemies; the empty instance expires.')

f,c,h=scene()
local a=f:enemy(48,55);local outside=f:enemy(48,55.1)
local b=f:enemy(160,95);local gap=f:enemy(60,120)
local friend=f:hero(2,40,0);local obj=c.register_objective(unit(60,0),'EV_002',8000)
local guarded=f:enemy(43,0);guarded.unit.flags['无敌']=true
road=assert(c.cast_spell(h,SPELL))
for i=1,6 do move(f,h,i*25,0) end
assert(a.hits==1 and outside.hits==0 and b.hits==0 and #road.segments==6)
for i=1,6 do move(f,h,150,i*25) end
assert(a.hits==2 and b.hits==1 and outside.hits==0 and gap.hits==0)
for i=1,6 do move(f,h,150,150-i*25) end
assert(b.hits==2 and a.hits==3 and #road.segments==18)
assert(not c.resolve(road.key..'.a18.t'..b.id,'spell',h,b,48))
local old=road.age;c.set_paused(true);f:step(18);assert(road.age==old and b.hits==2);c.set_paused(false)
f:step(8);local len=road.length;move(f,h,210,0);f:step(27)
assert(road.age==54 and road.ended=='expired' and road.length==len and a.hits==8 and b.hits==7)
assert(outside.hits==0 and gap.hits==0 and friend.hits==0 and obj.hits==0 and guarded.hits==0)
f:step(15);assert(a.hits==8)
print('PASS true L-turn, inclusive 55 cm edge, outside/gap miss, returning across the same segment hits once per pulse; pause, lingering and expiry.')

f,c,h=scene()
local bridge=f:enemy(400,0);local arrived=f:enemy(804,9)
road=assert(c.cast_spell(h,SPELL))
move(f,h,800,0);move(f,h,830,0);f:step(4)
assert(#road.segments==1 and road.length==30 and bridge.hits==0 and arrived.hits==1)
arrived.unit.p=point(1000,1000);f:step(6);assert(arrived.hits==1)
bridge.unit.p=point(801,8);f:step(6);assert(bridge.hits==1)
print('PASS no line after a discontinuous reposition; hit pulses use current live enemy coordinates.')

for _,reason in ipairs({'left','source_dead','boss_entry','round_ended','restart'}) do
    f,c,h=scene()
    local target=f:enemy(55,0,10);local next_target=f:enemy(58,2,1000)
    road=assert(c.cast_spell(h,SPELL))
    f.world.on_enemy_death=function(killed)
        assert(killed==target)
        if reason=='left' then c.leave_seat(1,'road_fixture')
        elseif reason=='source_dead' then c.set_ghost(h,true)
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear(reason) end
    end
    move(f,h,62,0);f:step(7)
    local ends=f:records('ROAD_END',SPELL)
    assert(road.ended==reason and #ends==1 and ends[1].hits=='1' and next_target.hits==0 and #c.rockyroad.instances()==0)
end
print('PASS synchronous lethal hit can remove the owner, open the boss, finish or reset mid-pulse; later targets and duplicate receipts are skipped.')

f,c,h=scene()
local p=f:hero(2,0,2);assert(c.apply_upgrade(p,SPELL));assert(c.apply_upgrade(h,SPELL))
local t=f:enemy(56,0);local strong=assert(c.cast_spell(h,SPELL));local weak=assert(c.cast_spell(p,SPELL))
move(f,h,58,0);move(f,p,58,2);f:step(4)
assert(t.hits==2 and math.abs(t.unit.hp-(10000-52.8-48))<.01 and strong.key~=weak.key)
c.leave_seat(1,'road_fixture');f:step(6);assert(strong.ended=='left' and weak.hits==2 and #c.rockyroad.instances()==1)
f,c,h=scene();c.set_autocast(true);f:step(125)
local entries=f:records('ROAD_START',SPELL);assert(#entries==2 and entries[1].tick==63 and entries[2].tick==125)
local demo=fixture(false);assert(not demo.c.apply_upgrade(demo:hero(1),SPELL))
print('PASS independent ranks and ownership; natural 0.32/s starts at 63 and 125 even in an empty arena; excluded from demo.')
