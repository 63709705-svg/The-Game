-- The same four effective ticks, target snapshots and receipt adapter used by production.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_017'
local function scene()
    local f=fixture(true,10000)
    local hero=f:hero(1)
    f.c.set_autocast(false)
    assert(not f.c.cast_spell(hero,SPELL) and f.c.apply_upgrade(hero,SPELL))
    return f,f.c,hero
end
local f,c,h=scene()
assert(not c.cast_spell(h,SPELL))
local outside=f:enemy(650.01,0)
assert(not c.cast_spell(h,SPELL))
local aim=f:enemy(650,0)
local g=assert(c.cast_spell(h,SPELL))
assert(g.target==aim and g.x==650 and g.y==0)
c.remove(aim,'fixture');c.remove(outside,'fixture');f:step(4)
assert(g.ended=='closed' and g.hits==0 and #c.slam.instances()==0)
print('PASS acquisition at 650 cm, no empty cast, vanishing target leaves the original fixed center and four-tick retirement.')

f,c,h=scene()
aim=f:enemy(250,0)
local pts={{25,162,1},{25,162.01,0},{150,72,2},{150.01,72,0},{65,-162,1},{65,-162.01,0},
           {100,115,1},{108,-53,3},{18,13,4},{22,0,4}}
local actors={}
for i,t in ipairs(pts) do actors[i]=f:enemy(250+t[1],t[2]) end
g=assert(c.cast_spell(h,SPELL))
for age=1,4 do
    f:step(1);assert(g.age==age and g.gap==150*(1-age/4))
    for i,t in ipairs(pts) do assert(actors[i].hits==(t[3]>0 and t[3]<=age and 1 or 0)) end
end
assert(aim.hits==1 and aim.unit.hp==9820 and g.hits==8 and not c.resolve(g.key..'.t'..aim.id,'spell',h,aim,180))
print('PASS curved timing excluded: both straight wall sweeps, exact transverse/longitudinal limits, 0.01 cm misses and a single hit at the seam.')

f,c,h=scene()
aim=f:enemy(240,0)
local crossing=f:enemy(340,220)
local miss=f:enemy(450,220)
g=assert(c.cast_spell(h,SPELL))
f:step(1);crossing.unit.p=point(340,-220);miss.unit.p=point(450,-220)
f:step(1)
assert(crossing.hits==1 and miss.hits==0 and g.hits==1)
crossing.unit.p=point(340,0)
c.set_paused(true);f:step(11)
assert(g.age==2 and g.hits==1 and not c.cast_spell(h,SPELL))
-- Moving a unit while paused must not create a swept segment on resumption.
miss.unit.p=point(330,220)
c.set_paused(false);f:step(2)
assert(crossing.hits==1 and miss.hits==0 and g.hits==2 and g.ended=='closed')
print('PASS crossing two moving walls between outside observations, length-axis rejection, pause/resume and one receipt per pair.')

f,c,h=scene()
aim=f:enemy(0,320)
local ally=f:hero(2,100,340)
local mark=c.register_objective(unit(-100,365),'EV_002',980)
local clear=f:enemy(-120,492)
g=assert(c.cast_spell(h,SPELL))
local d1=g.damage
assert(c.apply_upgrade(h,SPELL) and c.apply_upgrade(h,'UG_007'))
local enlarged=assert(c.cast_spell(h,SPELL))
assert(math.abs(g.dx)<.00001 and g.dy>0.999 and enlarged.half_length>g.half_length and enlarged.start_gap>g.start_gap
    and enlarged.half_width>g.half_width and g.damage==d1 and math.abs(enlarged.damage-198)<.001)
f:step(4)
assert(math.abs(ally.unit.hp-(100-18-19.8))<.001 and math.abs(mark.unit.hp-(980-180-198))<.001 and clear.hits<=1
    and g.ended=='closed' and enlarged.ended=='closed')
print('PASS rotated ownership axis, concurrent independent level/size snapshots, native allied 10 percent damage and hittable objectives.')

f,c,h=scene()
local peer=f:hero(2,800,0)
assert(c.apply_upgrade(peer,SPELL))
aim=f:enemy(250,0)
local second=f:enemy(800,350)
local a,b=assert(c.cast_spell(h,SPELL)),assert(c.cast_spell(peer,SPELL))
c.leave_seat(1,'native_leave')
assert(a.ended=='left' and not b.ended and c.slam.current(peer)==b)
f:step(4)
assert(b.ended=='closed' and second.hits==1 and aim.hits==0)
print('PASS simultaneous seat ownership and departure clean only the departing owner.')

for _,reason in ipairs({'source_dead','ghost','boss_entry','round_ended','restart'}) do
    f,c,h=scene()
    aim=f:enemy(230,0)
    local doomed=f:enemy(285,150,1)
    local survivor=f:enemy(300,132)
    g=assert(c.cast_spell(h,SPELL))
    f.world.on_enemy_death=function()
        if reason=='source_dead' then h.unit:kill_by()
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    f:step(4)
    local ends=f:records('SLAM_END',SPELL)
    assert(g.ended==(reason=='ghost' and 'source_dead' or reason) and survivor.hits==0 and #c.slam.instances()==0
        and #ends==1 and ends[1].hits=='1' and g.hits==1)
end
print('PASS reentrant native death, ghost, boss switch, settlement and restart prevent later contacts from the same sweep.')

f,c,h=scene()
aim=f:enemy(330,0)
c.set_autocast(true);f:step(200)
assert(#f:records('SLAM_START',SPELL)==math.floor(200*.35/20))
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.cast_spell(starter,SPELL))
print('PASS 0.35/s automatic scheduling over 200 effective ticks and complete-edition eligibility.')
