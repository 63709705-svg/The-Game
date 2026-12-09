-- Real spell clocks, nearest selection, movement and HP. Only the game SDK is simulated.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function scene(expanded)
    local f=fixture(expanded,3000)
    f.c.set_autocast(false)
    return f
end
do
    local f=scene(false)
    local h=f:hero(1)
    local other=f:enemy(760,100,800)
    local nearest=f:enemy(520,0,10)
    local shot=assert(f.c.cast(h))
    assert(shot.target==nearest and shot.aim==nearest.id)
    f:step(2)
    local x,y=shot.x,shot.y
    nearest.unit.p=point(390,250)
    f:step(1)
    assert(shot.x>x and shot.y>y and shot.target==nearest)
    local p2=f:hero(2,390,255)
    assert(f.c.cast(p2,nearest))
    f:step(4)
    assert(nearest.deaths==1 and nearest.hits==1 and shot.cancel_reason=='target_dead' and other.hits==0)
    assert(#f.c.projectiles()==0)
    print(('ORB nearest=%d far=%d before=(%.1f,%.1f) after=(%.1f,%.1f) dead_hits=1 far_hits=0'):format(
        nearest.id,other.id,x,y,shot.x,shot.y))
end
for _,entry in ipairs({7,40,0}) do
    local f=scene(false)
    local h=f:hero(1)
    assert(f.c.apply_upgrade(h,'SP_007'))
    local mark=assert(f.c.cast_spell(h,'SP_007'))
    local ring=f:enemy(mark.x+120,mark.y,1000)
    local entrant=f:enemy(mark.x+300,mark.y,1000)
    if entry>0 then
        f:step(entry-1)
        assert(ring.unit.hp==1000 and entrant.unit.hp==1000)
        entrant.unit.p=point(mark.x,mark.y)
    end
    f:step(85-f.t)
    local pulses=f:records('AREA_PULSE','SP_007')
    local reason=entry==0 and 'timeout' or 'contact'
    assert(#pulses==1 and pulses[1].reason==reason and pulses[1].tick==(entry==0 and 40 or entry))
    assert(ring.unit.hp==980 and entrant.unit.hp==(entry==0 and 1000 or 980))
    print(('MARK entry=%d tick=%d reason=%s ring_hp=%d entrant_hp=%d pulses=1'):format(
        entry,pulses[1].tick,reason,ring.unit.hp,entrant.unit.hp))
end
do
    local f=scene(false)
    local stand=f:enemy(0,0,1000)
    local walker=f:enemy(350,0,1000)
    local marks={}
    for seat=1,2 do
        local h=f:hero(seat,-500-seat*40,0)
        assert(f.c.apply_upgrade(h,'SP_013'))
        marks[seat]=assert(f.c.cast_spell(h,'SP_013',stand))
    end
    assert(marks[1].id~=marks[2].id)
    for tick=1,35 do
        if tick==9 or tick==21 then walker.unit.p=point(100,0) end
        if tick==11 then walker.unit.p=point(350,0) end
        local hp1,hp2=stand.unit.hp,walker.unit.hp
        f:step(1)
        assert(hp1-stand.unit.hp==(tick%10==0 and 20 or 0))
        assert(hp2-walker.unit.hp==((tick==10 or tick==30) and 20 or 0))
    end
    local pulses=f:records('AREA_PULSE','SP_013')
    assert(#pulses==6 and stand.hits==6 and walker.hits==4)
    print('VORTEX two seats, two fields: at 10/20/30 standing HP loss=20/20/20, walking HP loss=20/0/20; six pulses total')
end
do
    local f=scene(true)
    local nearest,entering,plants={},{},{}
    for seat=1,2 do
        local x=(seat-1)*1000
        local h=f:hero(seat,x,0)
        assert(f.c.apply_upgrade(h,'SP_022'))
        nearest[seat]=f:enemy(x+40,0,10)
        entering[seat]=f:enemy(x+450,0,1000)
        plants[seat]=assert(f.c.cast_spell(h,'SP_022'))
    end
    f:step(15)
    for seat=1,2 do
        assert(nearest[seat].deaths==1 and nearest[seat].hits==1 and entering[seat].hits==0)
        entering[seat].unit.p=point((seat-1)*1000+240,0)
    end
    f:step(15)
    local hits=f:records('VINE_HIT','SP_022')
    assert(#hits==4)
    for seat=1,2 do
        assert(plants[seat].hits==2 and entering[seat].unit.hp==881)
        local received={}
        for _,hit in ipairs(hits) do
            if tonumber(hit.source)==seat then received[tonumber(hit.target)]=hit.tick end
        end
        assert(received[nearest[seat].id]==15 and received[entering[seat].id]==30)
        print(('VINE seat=%d close_target=%d lethal_tick=15 next_target=%d next_tick=30 hp_after=881'):format(
            seat,nearest[seat].id,entering[seat].id))
    end
end
