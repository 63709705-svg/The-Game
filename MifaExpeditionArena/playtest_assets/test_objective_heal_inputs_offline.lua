-- Objective history used by the existing armor relic and by the planned healing relic.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(false)
local h1,h2=f:hero(1),f:hero(2)
local g=require('mifa_progression').new(f.world,f.c,{choices=false})

local function count(hero)
    return hero.build.relic_objectives or 0
end
local function success(event,round,tick)
    g.on_event_success{event=event,round=round or f.r,tick=tick or f.t}
end

assert(count(h1)==0 and count(h2)==0)
success('EV_001',f.r-1)
success('EV_002',f.r,f.t-1)
assert(count(h1)==0 and count(h2)==0)
success('EV_002')
success('EV_002')
assert(count(h1)==1 and count(h2)==1)
success('EV_001')
success('EV_001')
assert(count(h1)==2 and count(h2)==2)
g.leave_seat(2)
success('EV_004')
assert(count(h1)==3 and count(h2)==2)
g.reset()
assert(count(h1)==0)
print('PASS objective history before acquiring a relic: 0, 1, 2; repeated, stale and previous-round events ignored. Departed seat excluded; new run starts at zero.')
