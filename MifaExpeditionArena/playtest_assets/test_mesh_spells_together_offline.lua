-- All three spells share one owner and one target. Each must keep its own receipt and combat clock.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=fixture(true)
local combat,hero=room.c,room:hero(1)
combat.set_autocast(false)
local shared=room:enemy(100,0)
local last_row=room:enemy(340,0)
local outside=room:enemy(0,500)
local spells={'SP_016','SP_017','SP_019'}
local casts={}
for _,spell in ipairs(spells) do assert(combat.apply_upgrade(hero,spell)) end
for _,spell in ipairs(spells) do casts[spell]=assert(combat.cast_spell(hero,spell)) end
combat.set_paused(true)
room:step(12)
assert(shared.hits==0 and last_row.hits==0 and outside.hits==0)
combat.set_paused(false)
room:step(27)
local expected_hp=10000-180-80-47
assert(shared.hits==3 and math.abs(shared.unit:get_hp()-expected_hp)<.001,
    ('shared target received %d hits and has %.6f HP'):format(shared.hits,shared.unit:get_hp()))
assert(last_row.hits==1 and last_row.unit.hp==10000-80 and outside.hits==0)
local receipts={}
for _,spell in ipairs(spells) do
    local cast=casts[spell]
    assert(not receipts[cast.key])
    receipts[cast.key]=true
    local hits=room:records('DAMAGE_APPLIED',spell)
    assert(#hits==(spell=='SP_019' and 2 or 1))
    for _,hit in ipairs(hits) do
        assert(hit.key:sub(1,#cast.key+1)==cast.key..'.' and not receipts[hit.key])
        receipts[hit.key]=true
    end
end
combat.finish_round()
room:step(30)
assert(shared.hits==3 and last_row.hits==1 and outside.hits==0)
assert(#combat.scepter.instances()==0 and #combat.slam.instances()==0 and #combat.barrage.instances()==0)
print('PASS simultaneous mesh, slam and barrage: independent hits, distant row, pause and settlement cleanup.')
