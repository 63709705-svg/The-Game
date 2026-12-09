local fixture, unit, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function noop() end
package.loaded.mifa_boss_attacks_view = {new = function()
    return {prepare=noop, warning=noop, warning_arrow=noop, release_warning=noop, draw=noop, fire=noop,
        move=noop, finish=noop, stop_audio=noop, cue=noop, reveal_fan=noop, preview_tracking=noop,
        can_preview_fan=function() return false end, clear_warning_pool=noop}
end}
local Attacks = require 'mifa_boss_attacks'
local intervals = {74, 65, 57}
local fans = {{-24, 0, 24}, {-38, -18, 0, 18, 38}, {-42, -21, 0, 21, 42}}
local details = {'seats,phase,group,shot_key,kind,target,warn_tick,fire_tick,end_tick,end_reason,dx,dy'}

local function simulate(seats, phase)
    local f = fixture(false, 4000)
    f.world.boss_action = noop
    f.c.set_autocast(false)
    local boss = f.c.register_boss(unit(0,0), 2600 + (seats-1)*1950)
    boss.unit.set_facing = noop
    local heroes = {}
    for id=1,seats do
        heroes[id] = f:hero(id,0,0)
        heroes[id].unit:set_hp(10000)
    end
    local attacks = Attacks.new(f.world, f.c)
    attacks.start(boss, phase)
    local stop_new = 12 + 7 * intervals[phase]
    local max_homing = 0
    for tick=1,stop_new+140 do
        f.t=tick
        for id,h in ipairs(heroes) do
            local angle = .012*tick + (id-1)*math.pi/2
            local radius = id == 1 and 1400 or 1700
            h.unit.p = point(radius*math.cos(angle), radius*math.sin(angle))
        end
        attacks.step(tick, tick<=stop_new)
        max_homing = math.max(max_homing, attacks.state().homing_count)
    end
    local groups, by_key, fires, ends = {}, {}, {}, {}
    for _,w in ipairs(f:records('BOSS_WARN')) do
        local g = tonumber(w.group)
        assert(g>=1 and g<=8 and w.stage==tostring(phase) and w.target=='1')
        assert(w.tick==12+(g-1)*intervals[phase] and not by_key[w.key])
        by_key[w.key]=w
        groups[g] = groups[g] or {barrage=0, tracking=0, rays={}}
        groups[g][w.kind] = groups[g][w.kind]+1
        if w.kind=='barrage' then
            table.insert(groups[g].rays,{x=tonumber(w.dx),y=tonumber(w.dy)})
        end
    end
    for g=1,8 do
        local barrage = phase~=2 or g%2==1
        local tracking = phase==2 and g%2==0 or phase==3 and g%2==1
        assert(groups[g].barrage==(barrage and #fans[phase] or 0))
        assert(groups[g].tracking==(tracking and 1 or 0))
        if barrage then
            local rays=groups[g].rays
            local centre=rays[(#rays+1)//2]
            for i,ray in ipairs(rays) do
                local offset=math.rad(fans[phase][i])
                local ex=centre.x*math.cos(offset)-centre.y*math.sin(offset)
                local ey=centre.x*math.sin(offset)+centre.y*math.cos(offset)
                -- Compare unit vectors; a quarter degree equals a chord of 0.00437.
                assert((ray.x-ex)^2+(ray.y-ey)^2 < .00437^2)
            end
        end
    end
    for _,s in ipairs(f:records('BOSS_FIRE')) do
        local w = assert(by_key[s.key])
        assert(not fires[s.key] and s.tick-w.tick==(w.kind=='tracking' and 36 or 28))
        fires[s.key]=s
    end
    for _,s in ipairs(f:records('BOSS_SHOT_END')) do
        assert(fires[s.key] and not ends[s.key] and (s.reason=='timeout' or s.reason=='hit'))
        ends[s.key]=s
    end
    for key in pairs(by_key) do assert(fires[key] and ends[key]) end
    for _,w in ipairs(f:records('BOSS_WARN')) do
        local fire, ended = fires[w.key], ends[w.key]
        details[#details+1]=table.concat({seats,phase,w.group,w.key,w.kind,w.target,w.tick,
            fire.tick,ended.tick,ended.reason,w.dx,w.dy},',')
    end
    local state=attacks.state()
    assert(state.pending_count==0 and state.shot_count==0 and state.homing_count==0)
    assert(max_homing==(phase==1 and 0 or 2))
    local counts={tracking=0,barrage=0}
    for _,w in pairs(by_key) do counts[w.kind]=counts[w.kind]+1 end
    print(('seats=%d phase=%d groups=8 first=12 eighth=%d interval=%d fan=%d tracking=%d peak_tracking=%d warnings=%d fires=%d ends=%d final=0/0')
        :format(seats,phase,stop_new,intervals[phase],counts.barrage,counts.tracking,max_homing,
            #f:records('BOSS_WARN'),#f:records('BOSS_FIRE'),#f:records('BOSS_SHOT_END')))
end
for _,seats in ipairs({1,2,4}) do
    for phase=1,3 do simulate(seats,phase) end
end
assert(#details==277)
local own_path = debug.getinfo(1,'S').source:sub(2):gsub('\\','/')
local output = assert(io.open(assert(own_path:match('^(.*/)'))..'调度逐弹记录.csv', 'wb'))
output:write(table.concat(details,'\n'),'\n')
output:close()
