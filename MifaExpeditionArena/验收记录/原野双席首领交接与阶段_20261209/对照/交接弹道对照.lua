-- Lock two real AI projectiles in the same lanes as the two-client room.
local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Spitter=require 'mifa_spitter'
local Arena=require 'mifa_arena'
local function noop() end

local function run(handoff,distance)
    local sim
    local new=Spitter.new
    Spitter.new=function(w) sim=new(w);return sim end
    local f,h,ai,growth,advance=room(false)
    Spitter.new=new
    ai.set_ai(false)
    ai.set_spawning(false)
    local w=f.world
    local starts={{-902,-2488,1,'EN_005'},{-518,-2632,-1,'EN_012'}}
    local fire=9591
    h[3].unit.p=w.point(2000,2000)
    h[4].unit.p=w.point(2100,2000)
    f.t=fire-20
    for i,start in ipairs(starts) do
        local x,y,direction,kind=table.unpack(start)
        local actor=assert(ai.spawn(x,y,{kind=kind,fixture=true}))
        h[i].unit.p=w.point(x+direction*distance,y)
        sim.think({actor=actor},f.t,h[i],distance)
    end
    advance(9599)
    local lanes=ai.visible_lanes()
    assert(#lanes==2 and lanes[1].x==-710 and lanes[2].x==-710)
    local fired=f:records('SPIT_FIRE')
    assert(#fired==2 and fired[1].tick==fire and fired[2].tick==fire)
    advance(9600)  -- The field owns its final combat step, then training retires it.
    if handoff then
        Arena.end_expedition_field({enemies=ai,combat=f.c,growth=growth,
            seal={state=function()return {phase='idle',remaining=0} end,clear=noop},
            seal_view={reset=noop},element_view={reset=noop},road={clear=noop},
            feedback={clear=noop},record=w.record})
    end
    advance(9648)
    local ends=f:records('SPIT_END')
    local damage=f:records('DAMAGE_APPLIED')
    local hit=not handoff or distance==264
    local expected_tick=distance==264 and 9600 or (handoff and 9600 or 9616)
    assert(#ends==2 and #damage==(hit and 2 or 0))
    for i,e in ipairs(ends) do
        assert(e.key==fired[i].key and e.tick==expected_tick)
        assert(e.reason==(hit and 'hit' or 'reset'))
        assert(h[i].unit:get_hp()==(hit and 92 or 100))
    end
    assert(#ai.visible_lanes()==0)
    print(('handoff=%s target_distance=%d fire=%d last_tick_of_field=9600 ends=%d/%d reason=%s/%s hp=%g/%g damage=%d checked_through=9648')
        :format(tostring(handoff),distance,fire,ends[1].tick,ends[2].tick,ends[1].reason,ends[2].reason,h[1].unit:get_hp(),h[2].unit:get_hp(),#damage))
end
run(false,648)
run(true,648)
run(true,264)
run(true,265)
