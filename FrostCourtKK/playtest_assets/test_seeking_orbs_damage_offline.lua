-- Production account gating, seal awards, targeting and HP changes with simulated SDK objects.
local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Session=require 'mifa_account_session'
local f=fixture(false)
local c=f.c
c.set_autocast(false)
local seats={1,2,3,4}
local heroes={f:hero(1),f:hero(2,0,-1600),f:hero(3,-1700,0),f:hero(4,0,1700)}
c.select_role(4,'CH_002')
for seat,hero in ipairs(heroes) do
    hero.player.get_id=function() return seat end
    hero.player.saves={}
end
local account=Session.new{
    roster=function() return seats end,online=function() return true end,
    player=function(id) return heroes[id].player end,hero=c.hero,stats=c.spell_stats,record=f.world.record,
    backend={read=function(player,key) return player.saves[key] end,
        write=function(player,key,v) player.saves[key]=v end,upload=function() end},
}
account.prepare()
account.step()
account.step()
assert(account.ready())
for _,seat in ipairs({1,3,4}) do
    assert(account.settle(seat,{match_id='previous.r1',player_id=seat,outcome='loss',reason='all_down',
        ticks=200,kills=4,personal_kills=1,level=2,xp=0,total_xp=10,seal_success=true}))
end
account.depart()
assert(c.apply_upgrade(heroes[1],'SP_007'))
local growth=Progression.new(f.world,c,{pace='tuned',unlocked_imprint=account.imprint})
growth.on_seal_success({round=f.r,tick=f.t,event='EV_002'})
growth.activate_pending()
local rewards={}
local function choose(seat,id)
    local s=rewards[seat]
    return growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui')
end
for seat=1,4 do
    local s=growth.choice_state(seat)
    rewards[seat]=s
    local hunt
    for _,card in ipairs(s.choices) do if card.id=='AU_009' then hunt=card end end
    assert(s.offer_kind=='imprint' and s.reward_id)
    if seat==1 or seat==3 then
        assert(hunt and hunt.percent==35 and hunt.before==10 and hunt.after==13.5 and hunt.unit=='点')
    else
        assert(not hunt and not choose(seat,'AU_009'))
    end
end
assert(not growth.submit(2,f.r,rewards[1].batch_id,rewards[1].reward_id,'AU_009','ui'))
assert(choose(1,'AU_009') and choose(2,'AU_007') and choose(3,'AU_007') and choose(4,'AU_044'))
local ack,reason=choose(1,'AU_009')
assert(ack and reason=='already_submitted' and #f:records('CHOICE_APPLIED')==4)
assert(not c.preview_upgrade(heroes[1],'AU_009') and heroes[1].build.AU_009==1)
print('PASS four seal rewards: locked account, unlocked nonholder, unlocked teammate choosing another imprint, and one genuine hunter')

local function equal(actual,expected)
    assert(math.abs(actual-expected)<1e-6,('%.6f expected %.6f'):format(actual,expected))
end
local function resolve(shot,target,damage)
    local hp=target.unit:get_hp()
    for _=1,30 do
        if shot.resolved then break end
        f:step(1)
    end
    assert(shot.hit_actor==target)
    equal(shot.damage,damage)
    equal(hp-target.unit:get_hp(),damage)
end
-- Separate the seats by more than one acquisition radius so their targets cannot mix.
local older=f:enemy(240,0,220)
local nearer=f:enemy(0,90,400)
nearer.unit:set_hp(160)
local hunter=heroes[1]
local shot=assert(c.cast(hunter))
assert(shot.aim==older.id)
resolve(shot,older,13.5)
older.unit:set_hp(160)
shot=assert(c.cast(hunter))
assert(shot.aim==older.id and older.id<nearer.id)
resolve(shot,older,13.5)
c.remove(older,'test')
c.remove(nearer,'test')
for _,seat in ipairs({2,3}) do
    local origin=heroes[seat].unit:get_point()
    local x,y=origin:get_x(),origin:get_y()
    local near=f:enemy(x+70,y,180)
    local far=f:enemy(x,y+200,350)
    shot=assert(c.cast(heroes[seat]))
    assert(shot.aim==near.id)
    resolve(shot,near,10)
    assert(far.unit:get_hp()==350)
    c.remove(near,'test')
    c.remove(far,'test')
    f:step(3)
end
local lamp_target=f:enemy(60,1700,240)
assert(c.cast_spell(heroes[4],'SP_018'))
equal(240-lamp_target.unit:get_hp(),51)
c.remove(lamp_target,'test')
print('PASS HP loss by seat 13.50 / 10 / 10 / 51; equal current HP chooses stable spawn ID; nearest targeting preserved for both teammates')

assert(c.apply_upgrade(hunter,'UG_006'))
assert(c.apply_upgrade(hunter,'AU_008'))
local anchor=f:enemy(180,0,250)
local left=f:enemy(420,190,180)
local right=f:enemy(420,-190,180)
local parent=assert(c.cast(hunter))
resolve(parent,anchor,14.5)
local children={}
for _,child in ipairs(c.projectiles()) do
    if child.parent==parent.id then children[#children+1]=child end
end
assert(#children==2)
for i,target in ipairs({left,right}) do
    assert(children[i].aim==target.id and children[i].source==hunter and children[i].generation==1)
    equal(children[i].damage,7.25)
end
f:step(20)
assert(children[1].hit_actor==left and children[2].hit_actor==right)
equal(180-left.unit:get_hp(),7.25)
equal(180-right.unit:get_hp(),7.25)
assert(#c.projectiles()==0 and #f:records('ORB_SPLIT')==1)
local mark=assert(c.cast_spell(hunter,'SP_007'))
local mark_target=f:enemy(mark.x,mark.y,200)
f:step(1)
equal(200-mark_target.unit:get_hp(),22)
print('PASS strong spell +10% and orb hunt +35% give 14.50, two children deal 7.25 each, other spell with strong spell alone deals 22')
