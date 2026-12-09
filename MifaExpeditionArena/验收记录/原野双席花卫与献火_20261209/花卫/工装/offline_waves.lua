-- Exercise the ordinary time-driven director with the private fixture's starting positions.
-- Terrain geometry and formation offsets are production functions; engine navigation stays mocked here.
local _,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local layout=require 'mifa_map_layout'
local function get_sites()
    for i=1,16 do
        local k,v=debug.getupvalue(flower_fixture.start,i)
        if k=='sites' then return v end
    end
end
local sites=assert(get_sites())
for seats=1,2 do
    local f,h,ai=room(true)
    ai.set_ai(false)
    local native_points=f.world.layout.enemy_spawn_points
    for k in pairs(native_points) do native_points[k]=nil end
    for k,v in ipairs(layout.enemy_spawn_points) do native_points[k]=v end
    for k,v in pairs(layout) do if k~='enemy_spawn_points' then f.world.layout[k]=v end end
    h[1].unit.p=point(-300,-2200)
    h[2].unit.p=point(-400,-2300)
    for i=seats+1,4 do f.c.remove(h[i],'offline_roster') end
    local accepted
    for t=1,6500 do
        f.t=t;ai.step(t)
        if t>=4550 then
            for _,a in ipairs(f.c.enemies()) do
                if a.kind=='EN_012' then
                    local p=a.unit:get_point()
                    local test=sites({layout=layout},p:get_x(),p:get_y())
                    if test then accepted=accepted or {actor=a.id,x=p:get_x(),y=p:get_y(),tick=t}
                    else f.c.remove(a,'offline_site') end
                else f.c.remove(a,'offline_isolate') end
            end
        end
        local dec=f.world.expedition.state().last
        if accepted and dec and dec.tick>accepted.tick and dec.kind=='EN_005' and dec.sentry_alive==1 and dec.actor_id and dec.actor_id>0 then
            assert(accepted.tick>=4800 and t-accepted.tick<=450)
            print(('PASS offline first-map ordinary waves with %d eligible seat(s): stage-3 flower %d at %d (%d,%d), next accepted EN_005 at %d'):format(seats,accepted.actor,accepted.tick,accepted.x,accepted.y,t))
            accepted.followup=true
            break
        end
    end
    assert(accepted and accepted.followup,'no suitable wave in time')
end
