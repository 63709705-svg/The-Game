-- Shared end-to-end offline fixture for the old and merged default preview paths.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(nil)
local combat=f.c
local growth=require('mifa_progression').new(f.world,combat,{pace='tuned'})
local party={}
local coords={{0,0},{0,600},{-600,0},{600,600}}
for id,coord in ipairs(coords) do
    party[id]=f:hero(id,coord[1],coord[2])
    assert(not party[id].build.expanded_spells and not combat.preview_upgrade(party[id],'SP_006') and not combat.preview_upgrade(party[id],'SP_011'))
end
local serial=0
for level=2,9 do
    while growth.state().level<level do
        serial=serial+1
        local drop=assert(growth.on_enemy_death({id=30+serial,kind='EN_005',team='enemy',round=1,life=1,death_recorded=true},0,0))
        f.t=f.t+1;assert(growth.try_pickup(drop.id,1))
        for _=1,8 do f.t=f.t+1;growth.step() end
    end
    for seat=1,4 do
        local state=growth.choice_state(seat)
        local pick
        if level==2 then pick='UG_008'
        elseif level==3 or level==7 then pick=seat%2==1 and 'SP_007' or 'SP_013'
        elseif level==4 then pick='UG_006'
        elseif level==5 then pick=seat%2==1 and 'SP_013' or 'SP_007'
        elseif level==8 then pick='UG_007'
        else pick='SP_003' end
        local found=false
        for _,card in ipairs(state.choices) do
            assert(card.id~='SP_011' and card.id~='SP_006')
            if card.id==pick then found=true end
        end
        assert(found and growth.submit(seat,f.r,state.batch_id,state.reward_id,pick,'ui'))
    end
end
for id,xy in ipairs(coords) do
    local x,y=xy[1],xy[2]
    f:enemy(x-150,y,100000);f:enemy(x+220,y,100000);f:enemy(x-155,y+15,100000)
    assert(not combat.cast_spell(party[id],'SP_011'))
end
for round=1,3 do
    f:step(120)
    local paused=f.t
    combat.set_paused(true);for _=1,10 do combat.step() end
    assert(f.t==paused);combat.set_paused(false)
end
assert(#f:records('CAST_COMMITTED','SP_003')>12 and #f:records('AREA_CAST','SP_007')>16 and #f:records('AREA_CAST','SP_013')>=8)
assert(#f:records('CAST_COMMITTED','SP_011')==0 and #f:records('CAST_COMMITTED','SP_006')==0)
combat.finish_round();combat.clear('reset')
local storage,loads,uploads={},0,0
y3.save_data={load_table=function(p,slot,create) assert(p:get_id()==1 and slot==1 and create);loads=loads+1;return storage end}
local player={get_id=function()return 1 end,upload_save_data=function()uploads=uploads+1 end}
local payload={match_id='merge.r1',player_id=1,outcome='win',reason='survived',ticks=360,kills=0,personal_kills=0,level=9,xp=0,total_xp=0,reward=1}
local saved,status=require('mifa_training_save').submit(player,payload)
assert(saved and status=='submitted' and uploads==1 and loads==3)
print(('DEFAULT levels=2..9 seats=4 active_ticks=360 waiting_ticks=30 orb=%d mark=%d vortex=%d damage_receipts=%d native_test_double_loads=%d native_test_double_uploads=%d'):format(
    #f:records('CAST_COMMITTED','SP_003'),#f:records('AREA_CAST','SP_007'),#f:records('AREA_CAST','SP_013'),
    #f:records('DAMAGE_APPLIED'),loads,uploads))
