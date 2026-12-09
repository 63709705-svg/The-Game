-- Two real in-range targets, plus a real round reset and fresh reopen for every rank.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function near(a,b)assert(math.abs(a-b)<0.00001,('%g differs from %g'):format(a,b))end
for r=0,6 do
    local f=fixture(true);local c=f.c;local owner=f:hero(1,0,0)
    c.set_autocast(false)
    assert(c.apply_upgrade(owner,'SP_001'))
    for i=1,r do assert(c.apply_upgrade(owner,'AU_002')) end
    local targets={f:enemy(100,0,2000),f:enemy(150,0,2000)}
    assert(c.cast_spell(owner,'SP_001'))
    local d1,d2=2000-targets[1].unit:get_hp(),2000-targets[2].unit:get_hp()
    local share=104*(1+.2*r)/(1+r)
    near(d1,share);near(d2,r==0 and 0 or share)
    local old=c.beam.current(owner,1)
    local old2=c.beam.current(owner,2)
    c.set_paused(true)
    local pulses=#f:records('BEAM_PULSE')
    for i=1,50 do c.step();assert(not c.cast_spell(owner,'SP_001')) end
    assert(#f:records('BEAM_PULSE')==pulses and targets[1].hits==1 and targets[2].hits==(r==0 and 0 or 1))
    c.set_paused(false)
    c.finish_round()
    assert(old.ended=='round_ended' and (not old2 or old2.ended=='round_ended'))
    c.clear()
    f.r=f.r+1;f.t=0
    local fresh=f:hero(1,0,0);assert(not c.beam.current(fresh,1) and not c.beam.current(fresh,2))
    local untouched=f:enemy(100,0,2000);c.set_autocast(false)
    f:step(35);near(untouched.unit:get_hp(),2000)
    assert(c.apply_upgrade(fresh,'SP_001'));local new=assert(c.cast_spell(fresh,'SP_001'))
    assert(new~=old and new.key~=old.key and new.target==untouched and not c.beam.current(fresh,2))
    near(2000-untouched.unit:get_hp(),104)
    print(('PASS rank %d: two targets %.6f + %.6f = %.6f, pause: %d new pulses, reopened old lock %s / new %s'):format(r,d1,d2,d1+d2,0,old.key,new.key))
end
