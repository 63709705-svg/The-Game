-- Exercise the production contact keys when one build casts all three spells on the same tick.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true,3000)
local combat,hero=f.c,f:hero(1)
local enemy=f:enemy(240,0)
combat.set_autocast(false)
local casts={}
local keys={}
for _,spell in ipairs({'SP_008','SP_012','SP_010'}) do
    assert(combat.apply_upgrade(hero,spell))
    local cast=assert(combat.cast_spell(hero,spell))
    assert(not keys[cast.key],'spells must have distinct cast receipts')
    keys[cast.key],casts[spell]=true,cast
end
combat.set_paused(true)
f:step(30)
assert(enemy.hits==0)
for _,cast in pairs(casts) do assert(cast.age==0) end
combat.set_paused(false)
f:step(20)
assert(enemy.hits==4 and enemy.unit.hp==10000-201-57*2-128)
assert(casts.SP_008.ended=='landed' and casts.SP_012.ended=='returned' and casts.SP_010.hits==1)
for spell,cast in pairs(casts) do
    local hits=f:records('DAMAGE_APPLIED',spell)
    assert(#hits==(spell=='SP_012' and 2 or 1))
    for _,hit in ipairs(hits) do
        assert(hit.key:sub(1,#cast.key+1)==cast.key..'.' and not keys[hit.key])
        keys[hit.key]=true
        assert(not combat.resolve(hit.key,'spell',hero,enemy,100))
    end
end
combat.finish_round()
assert(casts.SP_010.ended=='round_ended' and #combat.familiar.instances()==0)
assert(#combat.returnblade.instances()==0 and combat.falling.fx_count()==0)
print('PASS one four-slot build: concurrent casts, distinct receipts, pause/resume, four independent hits on one target, expiry and settlement.')
