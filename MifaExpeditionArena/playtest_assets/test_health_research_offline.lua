-- Four camp accounts buy (or skip) the first health study, choose ordinary level cards and share two rescues.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Progression=require 'mifa_progression'
local Ghost=require 'mifa_ghost'
local Rescue=require 'mifa_rescue'
local f=fixture(false)
local c,w=f.c,f.world
local profile_key='T'..('4'):rep(32)..'HP'
local players,heroes,cache,disk={},{},{},{}
local fail_upload
local function copy(t)
    local other={}
    for k,v in pairs(t) do other[k]=v end
    return other
end
y3.save_data={load_table=function(player,slot,realtime)
    assert(realtime)
    if slot==1 then return {} end
    assert(slot==2)
    return cache[player:get_id()]
end}
for id=1,4 do
    heroes[id]=f:hero(id)
    players[id]=heroes[id].player
    players[id].get_id=function() return id end
    cache[id],disk[id]={},{}
    players[id].upload_save_data=function()
        if fail_upload==id then fail_upload=nil;error('injected interrupted upload') end
        disk[id]=copy(cache[id])
    end
end
assert(Account.seed_legacy(players[2],profile_key,{balance=300,rank=1,hunt_unlocked=true,paid={}}))
local store=Account.open(players[2],nil,profile_key)
assert(store.buy('previous.pull',0,'prepare','RS_002'))
assert(not Account.native.read(players[2],store.key):find('health_rank',1,true))
assert(Account.seed_legacy(players[4],profile_key,{balance=100,rank=0,hunt_unlocked=false,paid={}}))
local phase='prepare'
local session=Session.new{roster=function() return {1,2,3,4} end,online=function() return true end,
    player=function(id) return players[id] end,hero=c.hero,stats=c.spell_stats,round=w.round,
    phase=function() return phase end,record=w.record,profile_key=profile_key}
local function steps(n) for _=1,n do session.step() end end
local function round_state() return {phase=phase,round=f.r,host=1,match_id='health.r'..f.r} end
local screen,click,receive,packets=assert(loadfile('playtest_assets/camp_research_ui_fixture.lua'))()(players,session,round_state,w.record)
session.prepare();steps(2)
for id=1,4 do
    click(id,'research');click(id,'change_study');click(id,'change_study')
    local view=screen(id)
    assert(view.heading=='生息研' and view.first=='生息研 0 / 1 级' and view.second:find('+150 点',1,true))
    assert(view.buttons.buy.enabled==(id%2==0))
end
local ok,why=session.request(1,f.r,'buy_health','poor',0)
assert(not ok and why=='insufficient')
click(2,'buy')
local pending=packets[2]
receive[2](pending,players[2]);steps(7);receive[2](pending,players[2])
local view=screen(2)
assert(view.balance==100 and view.health_rank==1 and view.rank==1 and view.pull_rank==1 and view.hunt_unlocked)
assert(not view.buttons.buy.enabled and view.revision==2)
ok,why=store.buy(pending.nonce,0,'prepare','RS_004');assert(ok and why=='already_present')
ok,why=store.buy('another.health',1,'prepare','RS_004');assert(not ok and why=='max_rank')
ok,why=store.buy('previous.pull',0,'prepare','RS_002');assert(ok and why=='already_present')
fail_upload=4
click(4,'buy');steps(7)
view=screen(4)
assert(view.status=='purchase_failed' and view.balance==100 and view.health_rank==0 and not session.ready())
click(4,'retry_profile');steps(7)
view=screen(4)
assert(view.status=='ready' and view.balance==0 and view.health_rank==1 and view.revision==1 and session.ready())
local function check_health(expected)
    for id,value in ipairs(expected) do
        local u=heroes[id].unit
        assert(u:get_attr('最大生命')==value and u:get_hp()==value,('P%d expected %d, got %g/%g'):format(
            id,value,u:get_hp(),u:get_attr('最大生命')))
    end
end
check_health({100,100,100,100})
phase='battle';session.depart()
check_health({100,250,100,250})
ok,why=session.request(1,f.r,'buy_health','battle',0);assert(not ok and why=='wrong_phase')
print('PASS camp buys 100 coins at rank 1, four owners, interrupted P4 save/retry, P2 replay, previous damage/pull/hunt kept; base HP 100/250/100/250')

local growth=Progression.new(w,c,{pace='tuned',card_roll=function() return 0 end})
local source=100
local submit_level=dofile('playtest_assets/submit_level_card.lua')
for level=2,4 do
    while not growth.paused() do
        source=source+1
        assert(source<350,'level never opened')
        local orb=assert(growth.on_enemy_death({id=source,team='enemy',kind='EN_001',round=f.r,life=1,death_recorded=true},0,0))
        heroes[1].unit.p=point(orb.x,orb.y)
        f.t=f.t+1
        assert(growth.try_pickup(orb.id,1))
        for _=1,7 do f.t=f.t+1;growth.step() end
    end
    for id=1,4 do
        local s=growth.choice_state(id)
        assert(s.level==level)
        local option=s.choices[1].id
        if level==4 then
            option=(id>=3) and 'UG_001' or 'UG_003'
            local health
            for _,card in ipairs(s.choices) do if card.id=='UG_001' then health=card end end
            local prior=(id%2==0) and 150 or 0
            assert(health and health.delta==100 and health.before==prior and health.after==prior+100)
        end
        assert(submit_level(growth,id,s,option))
    end
end
check_health({100,250,200,350})
print('PASS normal level-four card adds 100 only for P3/P4; HP and max HP 100/250/200/350')

-- Only the Y3 unit and ghost presentation are simulated; combat death, rescue progress and rebirth use the game.
y3.player.with_local=function() end
y3.game.set_object_color=function() end
local serial=0
local function native_body(u)
    serial=serial+1
    u.id=serial
    function u:get_id() return self.id end
    function u:get_key() return 200801 end
    function u:set_point(p) self.p=p end
    function u:reborn(p) self.p=p;self.hp=self:get_attr('最大生命') end
    function u:add_state(name) self.flags[name]=true end
    function u:remove_state(name) self.flags[name]=nil end
    u.set_name=function() end
    u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range=u.set_name,u.set_name,u.set_name
    return u
end
y3.unit={create_unit=function(_,_,p) return native_body(unit(p:get_x(),p:get_y())) end}
for id,h in ipairs(heroes) do
    native_body(h.unit)
    h.unit.p=point(id<3 and -800 or 800,0)
end
local ghost,rescue=Ghost.new(w,c),Rescue.new(w,c)
w.on_hero_death=ghost.enter
w.on_hero_revive=function(h) rescue.on_revive(h.id);ghost.release(h,'revived') end
for _,id in ipairs({2,4}) do
    local h=heroes[id]
    local enemy=f:enemy(h.unit.p:get_x()+10,0)
    assert(c.melee(enemy,h,6,100))
    local hp=h.unit:get_hp()
    session.depart()
    assert(h.unit:get_hp()==hp,'replayed departure must not heal or stack maximum health')
    assert(c.melee(enemy,h,800,100) and ghost.unit(id))
end
for _=1,59 do f.t=f.t+1;rescue.step() end
assert(rescue.state().remaining==2 and rescue.state().targets[2].progress==59 and rescue.state().targets[4].progress==59)
f.t=f.t+1;rescue.step()
assert(rescue.state().remaining==0 and #f:records('RESCUE_COMPLETE')==2)
assert(c.alive(heroes[2]) and c.alive(heroes[4]) and heroes[2].unit:get_hp()==125 and heroes[4].unit:get_hp()==175)
print('PASS two genuine 60-tick rescues restore 125/250 and 175/350 HP; quota 2 -> 0')

rescue.finish();ghost.reset();c.clear('reset')
f.r=f.r+1;phase='prepare'
for id=1,4 do
    cache[id]=copy(disk[id])
    heroes[id]=c.register_hero{id=id,unit=unit(0,0),player=players[id]}
end
session.prepare();steps(2)
assert(session.snapshot(2).profile.rank==1 and session.snapshot(2).profile.pull_rank==1 and session.snapshot(2).profile.hunt_unlocked)
for id,h in ipairs(heroes) do
    local p=session.snapshot(id).profile
    assert(p.health_rank==(id%2==0 and 1 or 0) and p.balance==(id==2 and 100 or 0))
    assert(not h.build.UG_001)
end
phase='battle';session.depart()
check_health({100,250,100,250})
print('PASS cold camp reload and next departure 100/250/100/250, P2/P4 wallets 100/0, each health purchase charged once')
