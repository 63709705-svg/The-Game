-- Real casts and damage resolution. Fixture units provide positions, native HP and lifecycle callbacks.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function scene(spell)
    local f=fixture(true,8000)
    local c,h=f.c,f:hero(1)
    f:hero(2,2000,2000)
    c.set_autocast(false)
    if spell~='SP_003' then assert(c.apply_upgrade(h,spell)) end
    return f,c,h
end
local function event_order(f,spell,name)
    local seen={}
    for i,row in ipairs(f.events) do
        if row.spell==spell and row.event==name then seen[#seen+1]=i end
    end
    return seen
end
local function trace(f,spell,source,targets,expected)
    local rows=f:records('DAMAGE_APPLIED',spell)
    assert(#rows==#expected)
    local keys={}
    for i,row in ipairs(rows) do
        local actor=assert(targets[tonumber(row.target)])
        assert(row.key==expected[i] and not keys[row.key],row.key)
        keys[row.key]=true
        local before=actor.unit.hp
        assert(not f.c.resolve(row.key,'spell',source,actor,100) and actor.unit.hp==before)
        print(('SYNC04_CHAIN hit spell=%s tick=%d key=%s target=%s before=%s after=%s'):format(
            spell,row.tick,row.key,row.target,row.before,row.after))
    end
end

local spell='SP_004'
local f,c,h=scene(spell)
local lost=f:enemy(120,0,1000)
local a,b,far=f:enemy(240,60,1000),f:enemy(240,-60,1000),f:enemy(500,0,1000)
local w=assert(c.cast_spell(h,spell))
assert(w.target==lost)
f:step(1)
assert(c.resolve('fixture_wing_kill','spell',h,lost,1000))
f:step(50)
local locks=f:records('WINGS_LOCK',spell)
assert(#locks==4 and #f:records('WINGS_END',spell)==1)
for i,actor in ipairs({lost,a,b,far}) do assert(tonumber(locks[i].target)==actor.id) end
assert(locks[2].reason=='target_lost' and w.ended=='target_cap' and w.hits==3)
assert(a.unit.hp==835 and b.unit.hp==835 and far.unit.hp==835)
trace(f,spell,h,{[a.id]=a,[b.id]=b,[far.id]=far},
    {w.key..'.t'..a.id,w.key..'.t'..b.id,w.key..'.t'..far.id})
print(('SYNC04_CHAIN wings locks=%d,%d,%d,%d hits=%d end=%s'):format(lost.id,a.id,b.id,far.id,w.hits,w.ended))

f,c,h=scene(spell)
local lethal=f:enemy(60,0,10)
local spared=f:enemy(80,15,1000)
f.world.on_enemy_death=function(target)
    assert(target==lethal and c.leave_seat(1,'native_leave'))
end
w=assert(c.cast_spell(h,spell))
f:step(45)
local final_hit=event_order(f,spell,'WINGS_HIT')
local terminal=event_order(f,spell,'WINGS_END')
assert(#final_hit==1 and #terminal==1 and final_hit[1]<terminal[1])
assert(w.ended=='left' and w.hits==1 and not w.target and spared.unit.hp==1000)
assert(#f:records('WINGS_LOCK',spell)==1 and not c.cast_spell(h,spell))
print(('SYNC04_CHAIN wings_leave last_hit=%d end=%s spared_hp=%.2f'):format(lethal.id,w.ended,spared.unit.hp))

-- Synchronous settlement of wing 1 must finish its hit before wing 2 advances on the same tick.
f,c,h=scene(spell)
lethal=f:enemy(30,0,10)
local next_target=f:enemy(50,0,1000)
local first_wing=assert(c.cast_spell(h,spell))
local second_wing=assert(c.cast_spell(h,spell))
local redeliveries=0
f.world.on_enemy_death=function(target)
    assert(target==lethal)
    redeliveries=redeliveries+1
    c.wings.step()
end
f:step(5)
local wing_hits=f:records('WINGS_HIT',spell)
assert(redeliveries==1 and #wing_hits==3 and next_target.unit.hp==670)
assert(wing_hits[1].key==first_wing.key and tonumber(wing_hits[1].target)==lethal.id)
assert(wing_hits[2].key==second_wing.key and tonumber(wing_hits[2].target)==next_target.id)
assert(wing_hits[3].key==first_wing.key and tonumber(wing_hits[3].target)==next_target.id)
assert(first_wing.ended=='no_target' and second_wing.ended=='no_target')
print(('SYNC04_CHAIN wings_same_tick retry=%d hitkeys=%s,%s,%s hp=%.2f ends=%s,%s'):format(
    redeliveries,wing_hits[1].hitkey,wing_hits[2].hitkey,wing_hits[3].hitkey,next_target.unit.hp,first_wing.ended,second_wing.ended))

spell='SP_009'
f,c,h=scene(spell)
assert(c.apply_upgrade(h,'AU_076') and c.apply_upgrade(h,'AU_077'))
local removed=f:enemy(-360,0,10)
-- Both targets are equally far from the first blast and the bounce, inside both disks.
a,b=f:enemy(-497,6,1000),f:enemy(-497,-6,1000)
local left,right=f:enemy(-515.56,-155.56,1000),f:enemy(-515.56,155.56,1000)
local bomb=assert(c.cast_spell(h,spell))
f:step(1)
assert(c.resolve('fixture_bomb_kill','spell',h,removed,10))
local original_record=f.world.record
local repeated=0
f.world.record=function(kind,detail)
    original_record(kind,detail)
    if kind=='HEXBOMB_IMPACT' and detail:find(' node=2 ',1,true) then
        repeated=repeated+1
        c.hexbomb.step()
    end
end
f:step(50)
assert(repeated==1 and bomb.ended=='completed' and bomb.impacts==4 and bomb.hits==6)
assert(#bomb.nodes==4 and #c.hexbomb.instances()==0 and c.hexbomb.fx_count()==0)
assert(a.unit.hp==739.25 and b.unit.hp==739.25 and left.unit.hp==925.5 and right.unit.hp==925.5)
local target_map={[a.id]=a,[b.id]=b,[left.id]=left,[right.id]=right}
local function blast(node,victim) return bomb.key..'.n'..node..'.t'..victim.id end
trace(f,spell,h,target_map,{blast(1,a),blast(1,b),blast(2,a),blast(2,b),blast(3,left),blast(4,right)})
print(('SYNC04_CHAIN bomb impacts=%d nodes=%d hits=%d same_tick_retry=%d end=%s'):format(bomb.impacts,#bomb.nodes,bomb.hits,repeated,bomb.ended))

f,c,h=scene(spell)
assert(c.apply_upgrade(h,'AU_076') and c.apply_upgrade(h,'AU_077'))
local first=f:enemy(-360,0,1000)
lethal=f:enemy(-600,0,10)
spared=f:enemy(-590,0,1000)
f.world.on_enemy_death=function(target)
    assert(target==lethal and c.leave_seat(1,'native_disconnect'))
end
bomb=assert(c.cast_spell(h,spell))
f:step(50)
assert(bomb.ended=='left' and bomb.impacts==2 and bomb.hits==2 and first.unit.hp==851 and spared.unit.hp==1000)
assert(#f:records('HEXBOMB_END',spell)==1 and #c.hexbomb.instances()==0 and c.hexbomb.fx_count()==0)
print(('SYNC04_CHAIN bomb_leave last_node=2 end=%s spared_hp=%.2f'):format(bomb.ended,spared.unit.hp))

-- SP_003 snapshots already committed missiles. Losing a seat cancels an unlaunched second volley.
spell='SP_003'
f,c,h=scene(spell)
assert(c.apply_upgrade(h,'AU_008') and c.apply_upgrade(h,'AU_007'))
local anchor=f:enemy(300,0,1000)
left,right=f:enemy(590,170,1000),f:enemy(590,-170,1000)
local parent=assert(c.cast(h,anchor))
assert(c.pending_bursts()==1 and c.leave_seat(1,'native_leave') and c.pending_bursts()==0)
assert(not c.cast(h,anchor))
f:step(80)
local casts=f:records('CAST_COMMITTED',spell)
assert(#casts==3 and #f:records('ORB_SPLIT')==1 and #c.projectiles()==0)
assert(casts[2].parent==tostring(parent.id) and casts[3].parent==tostring(parent.id))
assert(casts[2].generation=='1' and casts[3].generation=='1')
assert(tonumber(casts[2].target)==left.id and tonumber(casts[3].target)==right.id)
assert(anchor.unit.hp==990 and left.unit.hp==995 and right.unit.hp==995)
trace(f,spell,h,{[anchor.id]=anchor,[left.id]=left,[right.id]=right},{parent.key,casts[2].key,casts[3].key})
print(('SYNC04_CHAIN orb_leave parent=%d children=%s,%s generation=1 pending=0'):format(parent.id,casts[2].cast,casts[3].cast))
print('SYNC04_CHAIN PASS')
