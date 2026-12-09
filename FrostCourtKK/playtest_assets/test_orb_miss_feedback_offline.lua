-- Production movement, contact, split and cleanup. Only SDK particle/audio handles are captured.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
local combat=f.c
combat.set_autocast(false)
local p1,p2=f:hero(1,-350,0),f:hero(2,380,310)
local fx,cues={},{}
local create=y3.particle.create
y3.particle.create=function(options)
    local effect=create(options)
    fx[#fx+1]=effect
    return effect
end
f.world.feedback={
    cue=function(kind,_,_,key) cues[key..kind]=true end,
    projectile=function(effect,owner,generation) effect.owner,effect.generation=owner,generation end,
}
local function fades()
    local found={}
    for _,effect in ipairs(fx) do if effect.options.type==102724 then found[#found+1]=effect end end
    return found
end
local function check_miss(shot,reason,previous)
    local list=fades()
    assert(#list==previous+1 and shot.cancel_reason==reason and not shot.resolved)
    local effect=list[#list]
    assert(effect.owner==1 and effect.alive and effect.options.height==78)
    assert(effect.options.target:get_x()==shot.x and effect.options.target:get_y()==shot.y)
    assert(not cues[shot.key..'hit'])
    return effect
end
local normal=f:enemy(380,0,40)
local hit=assert(combat.cast(p1,normal))
f:step(20)
assert(hit.resolved and normal.unit.hp==30 and #fades()==0 and cues[hit.key..'hit'])
combat.remove(normal,'test')
local dead=f:enemy(380,0,10)
local miss=assert(combat.cast(p1,dead))
local finisher=assert(combat.cast(p2,dead))
f:step(8)
assert(finisher.resolved and dead.deaths==1 and dead.hits==1 and cues[finisher.key..'hit'])
local lost=check_miss(miss,'target_dead',0)
combat.set_paused(true)
for i=1,24 do combat.step() end
assert(lost.alive)
combat.set_paused(false)
f:step(12)
assert(not lost.alive)
local function expiry(split)
    local dummy=f:enemy(380,0,50)
    local prev=#fades()
    if split then assert(combat.apply_upgrade(p1,'AU_008')) end
    local shot=assert(combat.cast(p1,dummy))
    dummy.unit.p=point(6000,0)
    f:step(60)
    local fade=check_miss(shot,'expired',prev)
    assert(dummy.unit.hp==50 and #combat.projectiles()==(split and 2 or 0))
    combat.remove(dummy,'test')
    return fade
end
local expired=expiry(false)
assert(expired.options.scale<lost.options.scale)
f:step(12)
assert(not expired.alive)
local parent=expiry(true)
for _,s in ipairs(combat.projectiles()) do assert(s.generation==1 and s.parent and s.damage==5) end
assert(#f:records('ORB_SPLIT')==1 and #f:records('DAMAGE_APPLIED')==2)
local prev=#fades()
combat.clear('reset')
assert(not parent.alive and #combat.projectiles()==0 and #fades()==prev)
f:step(80)
assert(#fades()==prev and #f:records('DAMAGE_APPLIED')==2)
print('PASS SP_003: normal hit=10, teammate lethal=10, missed damage/hit sounds=0; target loss+expiry at last point, pause, 12-tick cleanup, expiry split=2 and restart')
