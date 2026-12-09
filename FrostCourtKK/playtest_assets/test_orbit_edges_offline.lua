-- Exercise the real combat clock, continuous blade sweep and native damage receipts.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local SPELL='SP_002'
local function scene()
    local f=fixture(true)
    f.c.set_autocast(false)
    local h=f:hero(1)
    assert(f.c.apply_upgrade(h,SPELL))
    return f,h
end
local function close(a,b)return math.abs(a-b)<.001 end
local function polar(radius,angle)
    return radius*math.cos(math.rad(angle)),radius*math.sin(math.rad(angle))
end

local f,h=scene()
local c=f.c
local east=f:enemy(120,0)
local x,y=polar(175,9)
local swept=f:enemy(x,y) -- 27.4 cm from the blade at both sampled orientations, half-width 14.72.
local center=f:enemy(0,0)
local edge=f:enemy(198.73,0)
local ally=f:hero(2,0,120)
local objective=c.register_objective(unit(-120,0),'EV_002',800)
local protected=f:enemy(-150,0)
protected.unit.flags['无敌']=true
local blade=assert(c.cast_spell(h,SPELL))
assert(blade.age==0 and close(blade.half_width,14.72) and east.hits==1 and swept.hits==0)
assert(not c.cast_spell(h,SPELL))
f:step(1)
assert(blade.age==1 and blade.angle==18 and swept.hits==1)
c.step()
assert(blade.age==1 and swept.hits==1)
f:step(19)
assert(blade.lap==1 and blade.angle==360 and close(ally.unit.hp,87.2))
f:step(20)
assert(blade.age==40 and blade.angle==720 and blade.ended=='completed' and not c.orbit.current(h))
assert(swept.hits==2 and east.hits==2 and objective.hits==2 and close(objective.unit.hp,544))
assert(ally.hits==2 and close(ally.unit.hp,74.4) and center.hits==0 and edge.hits==0 and protected.hits==0)
local hits=f:records('DAMAGE_APPLIED',SPELL)
local keys={}
for _,r in ipairs(hits) do
    assert(not keys[r.key] and r.key==('%s.l%s.t%s'):format(blade.key,r.lap,r.target))
    keys[r.key]=true
end
assert(#hits==8 and not c.resolve(hits[1].key,'spell',h,east,128))
print('PASS two complete 360-degree turns, swept contact between samples, per-lap unique keys, ally 10%, objectives, inner/outer misses and invulnerability.')

-- Native translation can cross the blade even if the relative start and end positions both miss.
for _,moving in ipairs({'target','owner'}) do
    f,h=scene();c=f.c
    local victim=f:enemy(120,-55)
    blade=assert(c.cast_spell(h,SPELL))
    if moving=='target' then victim.unit.p=point(120,88) else h.unit.p=point(0,-143) end
    f:step(1)
    assert(victim.hits==1 and victim.unit.hp==9872)
    assert(blade.cy==(moving=='owner' and -143 or 0))
end
print('PASS moving target and moving caster cross the capsule within one tick, including movement of the orbit center.')

f,h=scene();c=f.c
local bystander=f:enemy(120,50)
blade=assert(c.cast_spell(h,SPELL))
c.set_paused(true)
bystander.unit.p=point(120,-55)
f:step(8)
assert(blade.age==0 and bystander.hits==0)
c.set_paused(false);f:step(1)
assert(blade.age==1 and bystander.hits==0)
assert(c.apply_upgrade(h,SPELL) and c.apply_upgrade(h,'UG_007'))
assert(blade.damage==128 and blade.radius==184)
f:step(39)
local upgraded=assert(c.cast_spell(h,SPELL))
assert(upgraded.key~=blade.key and close(upgraded.damage,140.8) and close(upgraded.radius,206.08))
print('PASS frozen clock/displacement, cast-time damage/radius snapshot, and independent upgraded cast.')

f,h=scene();c=f.c
local h2=f:hero(2,-240,0)
assert(c.apply_upgrade(h2,SPELL))
local shared=f:enemy(-120,0)
local first=assert(c.cast_spell(h,SPELL))
local second=assert(c.cast_spell(h2,SPELL))
assert(first.id~=second.id and first.key~=second.key)
f:step(40)
assert(shared.hits==4 and shared.unit.hp==9488)
print('PASS two holders each hit the same target once per revolution with separate receipts.')

for _,reason in ipairs({'left','source_dead','ghost','boss_entry','round_ended','restart'}) do
    f,h=scene();c=f.c
    local victim=f:enemy(110,0,10)
    local spared=f:enemy(115,0)
    f.world.on_enemy_death=function(actor)
        assert(actor==victim)
        if reason=='left' then c.leave_seat(1,'native_leave')
        elseif reason=='source_dead' then h.unit:kill_by();c.step()
        elseif reason=='ghost' then c.set_ghost(h,true)
        elseif reason=='boss_entry' then c.begin_boss()
        elseif reason=='round_ended' then c.finish_round()
        else c.clear('restart') end
    end
    blade=assert(c.cast_spell(h,SPELL))
    f:step(2)
    assert(not c.orbit.current(h) and spared.hits==0 and #f:records('ORBIT_END',SPELL)==1)
    assert(blade.ended==(reason=='ghost' and 'source_dead' or reason))
end
print('PASS death/contact callbacks that disconnect or kill the owner, ghost, enter boss, settle or restart; no late damage.')

f,h=scene();c=f.c;c.set_autocast(true)
f:step(99);assert(#f:records('ORBIT_START',SPELL)==0)
f:step(1);assert(c.orbit.current(h).age==0)
f:step(100);local casts=f:records('ORBIT_START',SPELL)
assert(#casts==2 and casts[1].tick==100 and casts[2].tick==200)
local legacy=fixture(false);local demo=legacy:hero(1)
assert(not legacy.c.apply_upgrade(demo,SPELL) and not legacy.c.cast_spell(demo,SPELL))
print('PASS automatic no-target cadence 100/200, and unchanged demo spell pool.')
