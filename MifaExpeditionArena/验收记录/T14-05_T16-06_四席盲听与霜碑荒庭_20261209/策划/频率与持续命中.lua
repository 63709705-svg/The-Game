-- Independent clocks: real cast accumulator, a live ground zone, separate repeat hits, actual pending choice.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local progression=require 'mifa_progression'
local build=require 'mifa_spell_build'
local function measure(up)
    local f=fixture(false)
    local c=f.c;local h=f:hero(1);local target=f:enemy(120,0,200000)
    local spell='SP_013'
    assert(c.apply_upgrade(h,spell))
    if up then assert(c.apply_upgrade(h,'UG_008')) end
    local rate=c.spell_stats(h,spell).frequency
    local g=progression.new(f.world,c,{pace='tuned',card_roll=function()return 0 end})
    c.set_autocast(true)
    local stopped=false
    for tick=1,510 do
        f:step(1)
        if #f:records('AREA_CAST',spell)==2 and not stopped then
            local at=f.t;local before=#f:records('AREA_PULSE',spell);local hp=target.unit:get_hp()
            assert(g.on_seal_success{round=f.r,tick=at,event='EV_002'})
            g.activate_pending();assert(g.paused());c.set_paused(true)
            local choice=g.choice_state(1)
            for _=1,37 do g.control_step();c.step() end
            assert(f.t==at and #f:records('AREA_PULSE',spell)==before and target.unit:get_hp()==hp)
            local now=g.choice_state(1)
            assert(choice.remaining_ticks-now.remaining_ticks==37)
            assert(g.submit(1,now.round,now.batch_id,now.reward_id,now.choices[1].id,'ui',now.revision))
            g.control_step();assert(not g.paused());c.set_paused(false);stopped=true
        end
    end
    local casts=f:records('AREA_CAST',spell)
    local pulses=f:records('AREA_PULSE',spell)
    local hits=f:records('DAMAGE_APPLIED',spell)
    local ends=f:records('AREA_END',spell)
    assert(stopped and #casts>=6 and #hits>=15 and #ends>=5)
    local ticks={}
    for i,cst in ipairs(casts) do
        ticks[i]=tonumber(cst.tick)
        assert(ticks[i]==math.ceil(i*20/rate-1e-8))
    end
    for i,e in ipairs(ends) do
        local start=ticks[i]
        assert(e.tick-start==30)
        local n=0
        for _,p in ipairs(pulses)do if p.id==e.id then n=n+1;assert(p.tick-start==10*n)end end
        assert(n==3)
        local hcount=0
        for _,hit in ipairs(hits)do if hit.cast==e.id then hcount=hcount+1;assert(hit.tick-start==10*hcount)end end
        assert(hcount==3)
    end
    print(('PASS %s rate=%.5f/s interval=%.5f battle ticks, cast ticks=%s, %d ended zones x 3 distinct damage ticks; lifetime=30, hits=+10/+20/+30; modal=37 control ticks'):format(up and 'one-speed-upgrade' or 'baseline',rate,20/rate,table.concat(ticks,','),#ends))
    return rate
end
local base,fast=measure(false),measure(true)
assert(fast>base and math.abs((20/fast)/(20/base)-base/fast)<1e-8)
