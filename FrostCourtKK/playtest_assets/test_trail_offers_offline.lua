-- The same XP drop must open valid options for each ordinary starting path.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true)
local heroes={f:hero(1),f:hero(2),f:hero(3),f:hero(4)}
local range_combat=require('mifa_spell_range_fixture').reward_combat(f.c,f.world.record)
local growth=require('mifa_progression').new(f.world,range_combat,{pace='tuned',general_options=require('mifa_spell_build').order})
local cards=require 'mifa_cardinal_check'
local paths={{},{},{},{}}
local offers={'SP_008,SP_012,SP_010','SP_009,SP_014,SP_015','SP_016,SP_017,SP_019','SP_020,SP_021,SP_022'}
local function save_path(seat)
    return function(level,choose) paths[seat][level]=choose(seat) end
end
cards.earn_batch_cards(save_path(1))
cards.earn_trail_cards(save_path(2))
cards.earn_mesh_cards(save_path(3))
cards.earn_guard_cards(save_path(4))
paths[1][22],paths[1][23]='SP_008','SP_008'
paths[2][22],paths[2][23]='SP_009','SP_009'
paths[3][22],paths[3][23]='SP_016','SP_016'
paths[4][22],paths[4][23]='SP_022','SP_022'
local serial=0
local submit_level=dofile('playtest_assets/submit_level_card.lua')
local function submit(seat,id)
    local reward=growth.choice_state(seat)
    return submit_level(growth,seat,reward,id)
end
for level=2,23 do
    while growth.state().level<level do
        serial=serial+1
        local drop=growth.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},0,0)
        f.t=f.t+1
        assert(growth.try_pickup(drop.id,1))
        for _=1,8 do f.t=f.t+1;growth.step() end
    end
    for seat=1,#heroes do
        if level==22 then
            local ids={}
            for _,choice in ipairs(growth.choice_state(seat).choices) do ids[#ids+1]=choice.id end
            assert(table.concat(ids,',')==offers[seat])
        end
        assert(submit(seat,paths[seat][level]),('seat %d level %d failed'):format(seat,level))
    end
end
growth.on_seal_success({event='EV_002',round=f.r,tick=f.t})
growth.activate_pending()
assert(not submit(1,'AU_077') and not submit(2,'AU_067'))
assert(submit(1,'AU_007') and submit(2,'AU_076') and submit(3,'AU_014'))
assert(submit(4,'AU_014'))
assert(heroes[2].build.AU_076==1 and not heroes[1].build.AU_076)
assert(not f.c.preview_upgrade(heroes[2],'AU_076'))
print('PASS four distinct level-22 offers in the same room, four rank-ups, exclusive fourth slots and per-owner seal branches.')

f=fixture(true)
local hero=f:hero(1)
local combat=f.c
combat.set_autocast(false)
local east,west,trail=f:enemy(200,0),f:enemy(-360,0),f:enemy(0,150)
local spells={'SP_009','SP_014','SP_015'}
for _,spell in ipairs(spells) do assert(combat.apply_upgrade(hero,spell)) end
for _,imprint in ipairs({'AU_076','AU_077','AU_067'}) do assert(combat.apply_upgrade(hero,imprint)) end
local casts={}
for _,spell in ipairs(spells) do casts[spell]=assert(combat.cast_spell(hero,spell)) end
for i=1,54 do
    if i<=24 then hero.unit.p=point(0,i*10) end
    f:step(1)
end
assert(east.unit.hp==10000-42 and west.unit.hp==10000-149)
assert(trail.hits>1 and trail.unit.hp==10000-trail.hits*48)
local receipts={}
for _,spell in ipairs(spells) do
    local cast=casts[spell]
    assert(cast.ended and not receipts[cast.key])
    receipts[cast.key]=true
    local hits=f:records('DAMAGE_APPLIED',spell)
    assert(#hits>0)
    for _,hit in ipairs(hits) do
        assert(not receipts[hit.key] and hit.key:sub(1,#cast.key+1)==cast.key..'.')
        receipts[hit.key]=true
    end
end
print('PASS all three spells and their imprints in one build: independent forward fan, rear explosion and walked trail, with unique damage receipts.')
