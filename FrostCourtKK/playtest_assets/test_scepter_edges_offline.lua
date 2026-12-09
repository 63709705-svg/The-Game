local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local SPELL='SP_016'
local function near(a,b)return math.abs(a-b)<.001 end
local function scene(bound)
    local f=fixture(true,bound or 2000)
    local c=f.c;c.set_autocast(false)
    local h=f:hero(1)
    assert(c.apply_upgrade(h,SPELL))
    return f,c,h
end
local function pair(f,c,h,x,y)
    local g=assert(c.cast_spell(h,SPELL))
    h.unit.p=point(x,y);f:step(20)
    assert(g.link and g.age==0)
    return g
end
local f,c,h=scene()
local along=f:enemy(60,36)
local off=f:enemy(60,36.1)
local cap=f:enemy(156,0)
local beyond=f:enemy(156.1,0)
local ally=f:hero(2,60,-20)
local prop=c.register_objective(unit(30,20),'EV_002',1000)
local shield=f:enemy(50,0);shield.unit.flags['无敌']=true
local g=pair(f,c,h,120,0)
assert(near(g.distance,120) and near(g.damage,47))
c.set_paused(true);f:step(40);assert(g.age==0 and along.hits==0)
c.set_paused(false);f:step(6);assert(along.hits==0)
f:step(1);assert(along.hits==1 and cap.hits==1 and off.hits==0 and beyond.hits==0 and shield.hits==0)
assert(near(ally.unit.hp,95.3) and near(prop.unit.hp,953))
assert(not c.resolve(g.key..'.p1.t'..along.id,'spell',h,along,47))
f:step(193)
assert(g.ended=='expired' and g.pulses==30 and not g.link and #c.scepter.instances()==0)
assert(along.hits==30 and cap.hits==30 and off.hits==0 and beyond.hits==0)
local pulses=f:records('SCEPTER_PULSE',SPELL)
for i,r in ipairs(pulses) do assert(tonumber(r.age)==math.ceil(i*20/3)) end
print('PASS inclusive capsule and end caps, allied and objective native damage, immunity, pause and 30 pulses through 200 ticks.')

f,c,h=scene()
while Build.spell_level(h.build,SPELL)<7 do assert(c.apply_upgrade(h,SPELL)) end
assert(Build.attune(h.build,SPELL,7,'EL_1'))
local base=c.spell_stats(h,SPELL).damage
g=assert(c.cast_spell(h,SPELL))
h.unit.p=point(360,480)
assert(c.apply_upgrade(h,'UG_006') and c.apply_upgrade(h,'UG_007') and c.apply_upgrade(h,SPELL))
local victim=f:enemy(180,240)
f:step(27)
assert(near(g.distance,600) and near(g.factor,.5) and near(g.radius,36) and near(g.damage,base*.5))
assert(near(victim.unit.hp,10000-base*.5) and #c.elements.state(victim).burns>0)
assert(c.scepter.remove_endpoint(g,2,'explicit') and not c.scepter.remove_endpoint(g,2,'explicit'))
assert(g.posts[1].fx and not g.posts[2].fx and not g.link)
f:step(20);assert(#f:records('SCEPTER_PULSE',SPELL)==1 and g.pulses==1)
for _,r in ipairs(f:records('DAMAGE_APPLIED',SPELL)) do assert(r.kind~='spell' or r.key==g.key..'.p1.t'..victim.id) end
c.set_paused(true);f:step(30);assert(g.age==27)
c.clear('restart');assert(not g.posts[1].fx and #c.scepter.instances()==0 and g.ended=='restart')
print('PASS diagonal 600-cm half damage, cast-time radius/power/elements, one endpoint removed, no further beam damage and paused restart.')

for _,span in ipairs({10,120,360,600,840,1100}) do
    f,c,h=scene();g=pair(f,c,h,-span,0)
    local expected=math.max(.25,1-math.max(0,span-120)/960)
    assert(near(g.factor,expected) and near(g.damage,47*expected))
end
f,c,h=scene(200);h.unit.p=point(180,0)
g=pair(f,c,h,180,0)
assert(near(g.distance,120) and g.posts[2].x<g.posts[1].x)
print('PASS continuous attenuation to 25% floor, direction reversal at the boundary for an idle holder.')

f,c,h=scene();local other=f:hero(2,400,0);assert(c.apply_upgrade(other,SPELL))
local left=c.cast_spell(h,SPELL);local right=c.cast_spell(other,SPELL)
assert(c.scepter.remove_endpoint(left,1,'before_link'));f:step(20)
assert(left.ended=='before_link' and not left.posts[2] and right.link and not right.ended)
c.leave_seat(2,'offline');assert(right.ended=='left' and not right.link and #c.scepter.instances()==0)
print('PASS independent simultaneous holders, prelink removal, surviving peer and owner cleanup.')

for _,reason in ipairs({'left','ghost','dead','boss_entry','round_ended','restart','endpoint'}) do
    f,c,h=scene()
    local lethal=f:enemy(40,0,10);local spared=f:enemy(80,0)
    g=pair(f,c,h,120,0)
    f.world.on_enemy_death=function(a)
        assert(a==lethal)
        if reason=='left' then c.leave_seat(1,'test')
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='dead' then h.unit:kill_by()
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        elseif reason=='endpoint' then c.scepter.remove_endpoint(g,2,'destroyed')
        else c.clear('restart') end
    end
    f:step(12)
    assert(lethal.hits==1 and spared.hits==0 and not g.link and g.pulses==1)
    if reason=='endpoint' then assert(g.posts[1].fx and not g.ended)
    else assert(g.ended and not g.posts[1].fx and not g.posts[2].fx) end
end
print('PASS synchronous death, leave, ghost, boss, settle, reset and endpoint removal interrupt the current pulse immediately.')

f,c,h=scene();c.set_autocast(true);f:step(520)
local starts=f:records('SCEPTER_START',SPELL)
assert(#starts==2 and starts[1].tick==250 and starts[2].tick==500)
assert(#f:records('SCEPTER_END',SPELL)==1 and #f:records('SCEPTER_LINK',SPELL)==2)
local demo=fixture(false);local player=demo:hero(1)
assert(not demo.c.apply_upgrade(player,SPELL) and not demo.c.cast_spell(player,SPELL))
print('PASS ordinary no-target scheduler emits every 12.5 seconds and automatically puts down both endpoints; demo pool unchanged.')
