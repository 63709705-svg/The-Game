-- Real expedition, enemy validation, seal death, combat and XP with stubbed engine units.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local function noop() end
local serial=0
arg.lua_mifa_legacy_enemy_models='yes'
y3.game.set_object_color=noop
y3.player.get_by_id=function(id) return {get_id=function()return id end} end
y3.unit={create_unit=function(_,_,p)
    local u=unit(p:get_x(),p:get_y())
    serial=serial+1
    u.id=serial
    function u:get_id() return self.id end
    function u:set_point(pos) self.p=pos end
    function u:replace_model(model) self.model=model end
    function u:get_model() return self.model end
    function u:add_state(name) self.flags[name]=true end
    u.set_reward_exp,u.set_name,u.set_scale,u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range=noop,noop,noop,noop,noop,noop
    u.set_animation_speed=noop
    return u
end}

local function run(reset_while_blocked)
    local f=fixture(false,2600)
    local c,w=f.c,f.world
    c.set_autocast(false)
    local h1,h2=f:hero(1,-1500,-1300),f:hero(2,-1200,-1400)
    w.expedition=require('mifa_expedition').new(w,c)
    w.layout.regions={spawn={x=0,y=0,radius=100},event_west={x=-1000,y=500,radius=350},event_east={x=1000,y=500,radius=350}}
    w.layout.roads,w.layout.road_half_width,w.layout.enemy_spawn_points={},0,{}
    local blocked=true
    w.layout.road_distance=function() return blocked and 0 or 900 end
    w.roster=function()return {1,2} end
    w.run='offline-seal'
    w.hero=function(id)return c.hero(id).unit end
    w.heroes,w.register_enemy,w.targetable,w.alive=c.heroes,c.register_enemy,c.targetable,c.alive
    local enemies=require('mifa_enemy').new(w)
    w.spawn_seal_enemy=enemies.spawn
    local growth=require('mifa_progression').new(w,c,{})
    w.on_enemy_death=growth.on_enemy_death
    local account=require('mifa_account_session').new{
        player=y3.player.get_by_id,roster=w.roster,online=function(id)return c.hero(id)~=nil end,
        round=w.round,phase=function()return 'battle' end,hero=c.hero,stats=c.spell_stats,record=w.record,
        backend=require('mifa_natural_party_check').room_accounts(),profile_key='T'..('f'):rep(32),
        relic_quests=require('mifa_chest_pin_rights_check').quest_definitions,
    }
    account.prepare();account.step();account.step();assert(account.ready());account.depart()
    w.on_quest_event=account.quest_event
    local seal=require('mifa_seal').new(w,c,true)
    w.on_objective_death=seal.on_death
    local successes=0
    w.on_seal_success=function(fact) successes=successes+1;growth.on_seal_success(fact) end
    seal.test_window(1,120)
    f.t=1;seal.before_combat()
    local marks=seal.state().targets
    assert(#marks==3)
    local function hit(h,a)
        local shot=assert(c.cast(h,a))
        f:step(2)
        assert(shot.hit_actor==a)
    end
    for slot,m in ipairs(marks) do
        local a=m.actor
        h1.unit.p,h2.unit.p=point(m.x-84,m.y),point(m.x+84,m.y)
        hit(h1,a);hit(h1,a)
        local winning,losing=assert(c.cast(h2,a)),assert(c.cast(h1,a))
        f:step(2)
        assert(winning.hit_actor==a and losing.cancel_reason=='target_dead' and a.deaths==1)
        seal.on_death(a)
        assert(not a.xp_orb_id and #f:records('SEAL_BREAK')==slot)
        assert(#f:records('SEAL_RELEASE_WAIT')==slot and #enemies.targets()==0)
        if reset_while_blocked then
            seal.reset('round_ended')
            blocked=false;f.t=f.t+24;seal.after_combat()
            assert(#f:records('SEAL_RELEASE')==0 and successes==0)
            assert(#f:records('ACCOUNT_RELIC_QUEST')==0)
            for seat=1,2 do
                local p=account.snapshot(seat).profile
                assert(p.revision==0 and not p.relic_unlocks.RL_015)
            end
            print('PASS clearing an unfinished seal before the final hit made zero account submissions')
            print('reset clears blocked release; no late enemy or reward')
            return
        end
        blocked=false
        f.t=f.t+24;seal.after_combat();seal.after_combat()
        local mobs=enemies.targets()
        assert(#mobs==1 and #f:records('SEAL_RELEASE')==slot)
        local mob=mobs[1]
        local pos=mob.unit:get_point()
        local x,y=pos:get_x(),pos:get_y()
        assert(mob.unit:get_hp()==30 and mob.kind=='EN_001' and (x-m.x)^2+(y-m.y)^2<=481^2)
        assert((x-(m.x+84))^2+(y-m.y)^2>=130^2 and (x-(m.x-84))^2+(y-m.y)^2>=130^2)
        h1.unit.p,h2.unit.p=point(x-84,y),point(x+320,y+210)
        hit(h1,mob);hit(h1,mob);hit(h1,mob)
        assert(mob.deaths==1 and mob.xp_orb_id and #f:records('XP_ORB_DROP')==slot)
        assert(not growth.on_enemy_death(mob,x,y))
        print(('slot %d: blocked, retried, one %s at (%.0f, %.0f); one orb worth %d')
            :format(slot,mob.kind,x,y,tonumber(f:records('XP_ORB_DROP')[slot].amount)))
        blocked=true
    end
    assert(successes==1 and seal.state().phase=='success' and #f:records('SEAL_END')==1)
    growth.on_seal_success{event='EV_002',round=f.r,tick=f.t}
    local receipts=f:records('ACCOUNT_RELIC_QUEST')
    assert(#receipts==2)
    for seat=1,2 do
        local p=account.snapshot(seat).profile
        local fact=receipts[seat]
        assert(fact.seat==tostring(seat) and fact.receipt=='offline-seal.r1.EV_002' and fact.status=='submitted')
        assert(p.relic_quests.TEST_META_A.progress==1 and p.relic_quests.TEST_META_A.completed)
        assert(p.relic_quests.TEST_META_B.progress==1 and p.relic_quests.TEST_META_B.completed)
        assert(p.revision==1 and p.relic_unlocks.RL_015 and #p.receipt.granted==1 and fact.granted=='RL_015')
        print(('PASS seat=%d receipt=%s status=%s tasks=2/2 granted=%s revision=%d'):format(seat,fact.receipt,fact.status,fact.granted,p.revision))
    end
    assert(#f:records('SEAL_BREAK')==3 and #f:records('SEAL_RELEASE')==3 and #f:records('XP_ORB_DROP')==3)
end
run(false)
run(true)
