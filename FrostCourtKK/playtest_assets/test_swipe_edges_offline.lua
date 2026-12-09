local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_021'
local function scene()
    local f=fixture(true,10000)
    local h=f:hero(1)
    f.c.set_autocast(false)
    assert(not f.c.cast_spell(h,SPELL) and f.c.apply_upgrade(h,SPELL))
    return f,f.c,h
end
local function polar(d,a)return d*math.cos(a),d*math.sin(a) end
local f,c,h=scene()
local half=math.asin(.75)
local specs={{100,-half,0},{100,-half-.0001,-1},{100,half,10},{100,half+.0001,-1},{200,0,5},
    {200.01,0,-1},{.01,0,5},{0,0,0},{120,math.pi,-1},{165,half*.58,8},{.00001,math.pi,-1}}
local actors={}
for _,sp in ipairs(specs) do actors[#actors+1]=f:enemy(polar(sp[1],sp[2])) end
local s=assert(c.cast_spell(h,SPELL))
for age=0,10 do
    if age>0 then f:step(1) end
    for i,sp in ipairs(specs) do
        local count=sp[3]>=0 and sp[3]<=age and 1 or 0
        local p=actors[i].unit.p
        assert(actors[i].hits==count,('boundary %d at %d expected %d actual %d x=%.9f y=%.9f radius=%.9f angle=%.9f'):
            format(i,age,count,actors[i].hits,p:get_x(),p:get_y(),s.radius,s.angle))
    end
end
assert(s.ended=='completed' and s.hits==6 and #c.swipe.instances()==0)
print('PASS closed start/end angular rays, exact 200 cm radius, 0.01 cm outside, coincident origin, tiny nonzero radii, rear exclusion and ten-tick termination.')

f,c,h=scene()
local a=f:enemy(225,0)
local moving=f:enemy(95,145)
local off=f:enemy(420,145)
s=assert(c.cast_spell(h,SPELL))
for i=1,10 do
    h.unit.p=point(10*i,0)
    if i==3 then h.unit.get_facing=function()return 180 end end
    if i==4 then moving.unit.p=point(95,-195);off.unit.p=point(420,-195) end
    if i==6 then moving.unit.p=point(150,45) end
    f:step(1)
    assert(s.cx==10*i and math.abs(s.heading)<.000001)
end
assert(a.hits==1 and moving.hits==1 and off.hits==0)
local logs=f:records('SWIPE_HIT',SPELL)
assert(#logs==2 and tonumber(logs[1].age)==4 and tonumber(logs[2].age)==5)
print('PASS grip follows translating owner, initial facing survives a 180-degree turn, moving target crosses the thin rotating edge between ticks and is struck once.')

f,c,h=scene()
local old=f:enemy(100,180)
s=assert(c.cast_spell(h,SPELL));f:step(3)
c.set_paused(true);f:step(8)
h.unit.p=point(20,0);old.unit.p=point(110,-190)
assert(s.age==3 and old.hits==0 and not c.cast_spell(h,SPELL))
c.set_paused(false);f:step(7)
assert(s.ended=='completed' and s.cx==20 and old.hits==0)
print('PASS pause freezes age and pending hits; resumed sweep discards all movement performed during the pause.')

f,c,h=scene()
local ally=f:hero(2,75,0)
local mark=c.register_objective(unit(125,0),'EV_002',850)
local outside=f:enemy(219,0)
local base=assert(c.cast_spell(h,SPELL))
assert(c.apply_upgrade(h,SPELL) and c.apply_upgrade(h,'UG_007'))
local larger=assert(c.cast_spell(h,SPELL))
assert(math.abs(base.radius-200)<.0001 and math.abs(larger.radius-224)<.0001 and base.key~=larger.key
    and math.abs(base.half_angle-larger.half_angle)<.00001)
f:step(10)
assert(math.abs(ally.unit.hp-(100-13.8-15.18))<.001 and math.abs(mark.unit.hp-(850-138-151.8))<.001
    and outside.hits==1 and base.hits==2 and larger.hits==3)
assert(not c.resolve(base.key..'.t'..mark.id,'spell',h,mark,138))
print('PASS concurrent cast snapshots, 12 percent size growth of width and reach, independent same-target receipts, 10 percent allied damage and objective hits.')

f,c,h=scene()
local peer=f:hero(2,0,450);peer.unit.get_facing=function()return 180 end
assert(c.apply_upgrade(peer,SPELL))
local mine=f:enemy(130,0)
local theirs=f:enemy(-130,450)
local one,two=assert(c.cast_spell(h,SPELL)),assert(c.cast_spell(peer,SPELL))
c.leave_seat(1,'native_leave')
f:step(10)
assert(one.ended=='left' and two.ended=='completed' and mine.hits==0 and theirs.hits==1 and #c.swipe.instances()==0)
print('PASS opposite-facing independent owners and departure cleanup.')

for _,stop in ipairs({'source_dead','ghost','boss_entry','round_ended','restart'}) do
    f,c,h=scene()
    local doomed=f:enemy(115,0,1)
    local next_actor=f:enemy(140,0)
    s=assert(c.cast_spell(h,SPELL))
    f.world.on_enemy_death=function()
        if stop=='source_dead' then h.unit:kill_by()
        elseif stop=='ghost' then c.set_ghost(h,true)
        elseif stop=='boss_entry' then c.begin_boss()
        elseif stop=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    f:step(10)
    local ends=f:records('SWIPE_END',SPELL)
    assert(s.ended==(stop=='ghost' and 'source_dead' or stop) and s.hits==1 and next_actor.hits==0
        and #c.swipe.instances()==0 and #ends==1 and ends[1].hits=='1')
end
print('PASS reentrant native death, ghost, boss entry, settlement and restart stop further hits and record the completed native contact.')

f,c,h=scene()
c.set_autocast(true);f:step(200)
assert(#f:records('SWIPE_START',SPELL)==math.floor(200*.75/20))
local demo=fixture(false);local starter=demo:hero(1)
assert(not demo.c.apply_upgrade(starter,SPELL) and not demo.c.cast_spell(starter,SPELL))
print('PASS 0.75/s empty-field automatic cadence and complete-edition eligibility.')
