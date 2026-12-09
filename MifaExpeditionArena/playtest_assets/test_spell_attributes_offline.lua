-- The actor table, option previews, dispatch, collision and battle clocks are the game modules.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local function near(a,b) assert(math.abs(a-b)<1e-7,('%g ~= %g'):format(a,b)) end
local total,two=0,0
for _,spell in ipairs(Build.spells) do
    local f=fixture(true)
    local c=f.c
    local h,ally=f:hero(1),f:hero(2)
    if spell~='SP_003' then
        assert(#Build.spell_upgrade_options(h.build,spell)==0)
        assert(not c.apply_upgrade(h,spell..'_DAMAGE'))
        assert(c.apply_upgrade(h,spell) and c.apply_upgrade(ally,spell))
    else
        assert(c.apply_upgrade(h,'SP_007'))
    end
    local other=spell=='SP_003' and 'SP_007' or 'SP_003'
    local peer=c.spell_stats(ally,spell)
    local neighbor=c.spell_stats(h,other)
    local cards=Build.spell_upgrade_options(h.build,spell)
    assert(#cards==2 or #cards==3)
    if #cards==2 then two=two+1 end
    assert(not h.build.spell_upgrades,'rendering the preview mutated its owner')
    for _,card in ipairs(cards) do
        local attr=card.stat
        assert(card.spell_id==spell and card.category=='spell_upgrade' and Build.spell_upgrade_owner(card.id)==spell)
        assert(card.before_rank==0 and card.after_rank==1 and card.after>card.before)
        assert(not c.apply_upgrade(h,card.id,card.tier%4+1),'forged rarity')
        local old_shot=c.spell_stats(h,spell)
        local ok,applied=c.apply_upgrade(h,card.id,card.tier)
        assert(ok and applied.tier==card.tier and applied.delta==card.delta)
        near(old_shot[attr],card.before);near(c.spell_stats(h,spell)[attr],card.after)
        local next_preview=c.preview_upgrade(h,card.id)
        assert(next_preview.before_rank==1 and next_preview.after_rank==2)
        near(next_preview.before,card.after)
        assert(Build.spell_level(h.build,spell)==1 and not h.build.attunements)
        near(c.spell_stats(ally,spell)[attr],peer[attr])
        if neighbor[attr] then near(c.spell_stats(h,other)[attr],neighbor[attr]) end
        assert(not ally.build.spell_upgrades)
        total=total+1
    end
    assert(not c.preview_upgrade(h,spell..'_UNKNOWN'))
    local final=c.spell_stats(h,spell)
    assert(c.apply_upgrade(h,spell))
    near(c.spell_stats(h,spell).damage,final.damage*1.1)
    c.clear('reset')
    local fresh=f:hero(1)
    assert(not fresh.build.spell_upgrades)
end
assert(two==7 and total==68)
print(('PASS 25 spell models, %d eligible cards and %d two-card pools; frozen values, ranks, forged tier, cooldown, remote seat and other spells isolated'):format(total,two))

local f=fixture(true)
local c,h=f.c,f:hero(1)
c.set_autocast(false)
local target=f:enemy(100,0)
assert(c.apply_upgrade(h,'SP_011'))
local old=assert(c.cast_spell(h,'SP_011',target))
assert(c.apply_upgrade(h,'SP_011_DAMAGE'))
local new=assert(c.cast_spell(h,'SP_011',target))
near(old.damage,140);near(new.damage,154)
f:step(2);near(target.unit:get_hp(),10000-140-154)
target.unit.p=point(950,0)
assert(not c.cast_spell(h,'SP_011',target))
assert(c.apply_upgrade(h,'SP_011_RANGE'))
assert(c.cast_spell(h,'SP_011',target));f:step(17)
near(target.unit:get_hp(),10000-140-154*2)
c.clear('reset')
print('PASS live missile snapshots 140 / 154 damage, existing projectile not rewritten, range 900 -> 990 cm hits the outside target')

f=fixture(false);c,h=f.c,f:hero(1)
c.set_autocast(false)
local bystander=f:enemy(-160+185,0)
assert(c.apply_upgrade(h,'SP_007'))
local small=assert(c.cast_spell(h,'SP_007'))
assert(c.apply_upgrade(h,'SP_007_SIZE'))
local large=assert(c.cast_spell(h,'SP_007'))
near(small.radius,170);near(large.radius,198.9)
f:step(40);near(bystander.unit:get_hp(),9980)
c.clear('reset')
print('PASS base expedition trap: only the enlarged cast hits an enemy at 185 cm')

f=fixture(true);c,h=f.c,f:hero(1)
c.set_autocast(false)
target=f:enemy(100,0,20000)
assert(c.apply_upgrade(h,'SP_010'))
local original=assert(c.cast_spell(h,'SP_010'))
local preview=c.preview_upgrade(h,'SP_010_LIFE')
assert(preview.tier==2 and preview.before==4.4 and preview.after==5.05)
assert(c.apply_upgrade(h,'SP_010_LIFE'))
local extended=assert(c.cast_spell(h,'SP_010'))
f:step(100)
assert(original.hits==4 and original.ended=='expired' and extended.hits==5 and not extended.ended)
f:step(1);assert(extended.ended=='expired')
near(target.unit:get_hp(),20000-9*128)
c.clear('reset')
print('PASS familiar lifetime 88 -> 101 ticks and four -> five real attacks')

local function count_casts(upgrade)
    local sim=fixture(false)
    local hero=sim:hero(1);sim:enemy(300,0,20000)
    if upgrade then assert(sim.c.apply_upgrade(hero,'SP_003_RATE')) end
    sim:step(200)
    local n=#sim:records('CAST_COMMITTED','SP_003')
    sim.c.clear('reset');return n
end
assert(count_casts(false)==10 and count_casts(true)==11)
print('PASS real orb scheduler: ten versus eleven casts in 200 battle ticks with no generic cast-speed cards')
