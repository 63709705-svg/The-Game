-- An independent check of the production group windup, choice pulse and frozen projectile.
-- Original fixture creates four graphically mocked actors. Only P1/P2 are eligible targets.
local _,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local f,h,ai,g,advance=room(false,{relic_roll=function(lo) return lo end})
ai.set_spawning(false)
for i=1,4 do h[i].unit.p=point(1500,100*i) end
local flower=assert(ai.spawn(0,0,{kind='EN_012',fixture=true,pack_slot=1}))
h[1].unit.p=point(-761,0);h[2].unit.p=point(760,0)
advance(5)
local warning=assert(f:records('SPIT_WARN')[1])
assert(warning.target=='2' and tonumber(warning.fire_at)-warning.tick==30)
advance(tonumber(warning.fire_at)+4)
local fired=assert(f:records('SPIT_FIRE')[1])
assert(fired.key==warning.key and tonumber(fired.speed)==24)
local lane=assert(ai.visible_lanes()[1])
local initial=f.t
assert(g.on_chest_open{round=f.r,tick=f.t,id='offline_natural_source',opener=1,source='natural'})
g.activate_pending()
assert(g.paused())
local pause_api=require('mifa_arena').update_choice_pause
local freeze
local function set_freeze(value)
    if freeze~=value then ai.set_paused(value);f.c.set_paused(value);freeze=value end
end
for _=1,50 do
    assert(pause_api(g,freeze,false,set_freeze,function()return false end)=='waiting')
end
local now=ai.visible_lanes()[1]
assert(f.t==initial and now.x==lane.x and now.y==lane.y and #f:records('SPIT_END')==0)
for seat=1,4 do
    local s=g.choice_state(seat)
    if s.reward_id then assert(g.submit(seat,f.r,s.batch_id,s.reward_id,s.choices[1].id,'local_test',s.revision)) end
end
assert(not g.paused())
pause_api(g,freeze,false,set_freeze,function()return false end)
advance(f.t+42)
local hit=assert(f:records('SPIT_END')[1])
assert(hit.key==fired.key and hit.reason=='hit' and hit.hit=='2' and h[2].unit:get_hp()==92)
assert(h[1].unit:get_hp()==100 and flower.unit.orders==0)
print(('PASS grouped warning at %d, fire at %d, 50 choice-control pulses froze shot %s at tick %d and (%.1f,%.1f); same shot then hit P2, HP 100->92'):format(warning.tick,fired.tick,fired.key,initial,lane.x,lane.y))
