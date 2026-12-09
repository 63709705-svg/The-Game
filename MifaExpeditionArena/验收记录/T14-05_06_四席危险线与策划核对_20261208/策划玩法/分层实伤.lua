-- Run from the Y3 project directory with the bundled Lua 5.4 offline runner.
local room_fixture, _, point = assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function near(value, expected)
    assert(math.abs(value-expected)<1e-6, ('expected %.7f, got %.7f'):format(expected,value))
end

-- One second per revolution. Move the owner during the first lap, then freeze
-- the owner (the spell clock keeps ticking) for the whole second lap.
local orbit=room_fixture(true)
orbit.c.set_autocast(false)
local walker=orbit:hero(1)
assert(orbit.c.apply_upgrade(walker,'SP_002'))
local stats=orbit.c.spell_stats(walker,'SP_002')
near(stats.damage,128)
near(stats.frequency,.2)
local marker=orbit:enemy(0,110,1500)
local cast=assert(orbit.c.cast_spell(walker,'SP_002'))
near(cast.radius,184)
for i=1,20 do
    walker.unit.p=point(i*2,0)
    orbit:step(1)
end
near(marker.unit:get_hp(),1372)
assert(marker.hits==1 and cast.cx==40)
orbit:step(20)
near(marker.unit:get_hp(),1244)
assert(marker.hits==2 and cast.ended=='completed' and not orbit.c.orbit.current(walker))
local strokes=orbit:records('DAMAGE_APPLIED','SP_002')
assert(#strokes==2 and strokes[1].lap~=strokes[2].lap and strokes[1].key~=strokes[2].key)
print(('SP_002 owner=(0,0)->(40,0)->(40,0) target_hp=1500->1372->1244 hits=1+1 ticks=%d,%d')
    :format(strokes[1].tick,strokes[2].tick))
orbit.c.finish_round()

local beams=room_fixture(true)
beams.c.set_autocast(false)
local holder=beams:hero(1)
assert(beams.c.apply_upgrade(holder,'SP_001'))
local beam_stats=beams.c.spell_stats(holder,'SP_001')
near(beam_stats.damage,104)
near(beam_stats.frequency,1.9)
assert(not beams.c.cast_spell(holder,'SP_001') and not beams.c.beam.current(holder))
local close_enemy=beams:enemy(100,0,104)
local distant=beams:enemy(700,0,750)
beams:step(1)
assert(beams.c.cast_spell(holder,'SP_001'))
assert(close_enemy.unit:get_hp()==0 and close_enemy.deaths==1)
for _=1,11 do beams:step(1);beams.c.cast_spell(holder,'SP_001') end
assert(beams.c.beam.current(holder).target==distant and distant.unit:get_hp()==646)
distant.unit.p=point(751,0)
for _=1,25 do beams:step(1);beams.c.cast_spell(holder,'SP_001') end
assert(not beams.c.beam.current(holder) and distant.unit:get_hp()==646 and #beams:records('DAMAGE_APPLIED','SP_001')==2)
print('SP_001 empty=0 locked_near_hp=104->0 relocked_700cm_hp=750->646 outside_751cm_hp=646 for 25 ticks')
beams.c.finish_round()
local function learn(room,hero,id,count)
    for _=1,count do assert(room.c.apply_upgrade(hero,id)) end
end

for rank=0,6 do
    for _,target_count in ipairs({1,8}) do
        local room=room_fixture(true)
        room.c.set_autocast(false)
        local hero=room:hero(1)
        learn(room,hero,'SP_001',1)
        learn(room,hero,'AU_002',rank)
        local targets={}
        for i=1,target_count do targets[i]=room:enemy(i*45,0,2000) end
        assert(room.c.cast_spell(hero,'SP_001'))
        local share=104*(1+.2*rank)/(1+rank)
        local count=math.min(target_count,1+rank)
        local sum=0
        for i,target in ipairs(targets) do
            local loss=2000-target.unit:get_hp()
            near(loss,i<=count and share or 0)
            sum=sum+loss
        end
        near(sum,count*share)
        assert(#room:records('DAMAGE_APPLIED','SP_001')==count)
        if rank==6 then assert(not room.c.apply_upgrade(hero,'AU_002')) end
        print(('AU_002 rank=%d targets=%d hits=%d per=%.6f total=%.6f'):format(rank,target_count,count,share,sum))
        room.c.finish_round()
    end
end

for rank=0,6 do
    for _,trigger in ipairs({'hit','expired'}) do
        local room=room_fixture(false,10000)
        room.c.set_autocast(false)
        local hero=room:hero(1)
        learn(room,hero,'AU_008',rank)
        if rank==6 then assert(not room.c.apply_upgrade(hero,'AU_008')) end
        local target=room:enemy(380,0,1000)
        local parent=assert(room.c.cast(hero,target))
        assert(parent.damage==10)
        if trigger=='expired' then target.unit.p=point(7500,0) end
        for _=1,80 do
            room:step(1)
            if parent.resolved or parent.cancel_reason then break end
        end
        local parent_loss=1000-target.unit:get_hp()
        if trigger=='hit' then assert(parent.resolved);near(parent_loss,10)
        else assert(parent.cancel_reason=='expired');near(parent_loss,0) end
        local kids=room.c.projectiles()
        local expected=rank==0 and 0 or rank+1
        assert(#kids==expected)
        local ids={}
        local receiver
        for i,child in ipairs(kids) do
            assert(not ids[child.key] and child.parent==parent.id and child.generation==1)
            ids[child.key]=true
            near(child.damage,5)
            if i==1 then receiver=room:enemy(child.x+35*child.dx,child.y+35*child.dy,1000) end
        end
        room:step(85)
        local actual=0
        for _,rec in ipairs(room:records('DAMAGE_APPLIED','SP_003')) do
            if ids[rec.key] then
                assert(receiver and tonumber(rec.target)==receiver.id)
                actual=actual+1
            end
        end
        local loss=receiver and 1000-receiver.unit:get_hp() or 0
        near(loss,5*actual)
        assert(rank==0 or actual>0)
        local families=room:records('ORB_SPLIT')
        assert(#families==(rank==0 and 0 or 1))
        if rank>0 then assert(families[1].reason==trigger and tonumber(families[1].count)==expected) end
        assert(#room.c.projectiles()==0 and #room:records('CAST_COMMITTED','SP_003')==1+expected)
        print(('AU_008 rank=%d trigger=%s parent_hp_loss=%d children=%d child_hits=%d child_hp_loss=%d generations=%d')
            :format(rank,trigger,parent_loss,expected,actual,loss,rank==0 and 0 or 1))
        room.c.finish_round()
    end
end
