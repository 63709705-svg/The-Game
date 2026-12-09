-- Four seats share one real seal reward batch; only engine objects and message transport are local fixtures.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Progression=require 'mifa_progression'
local Seal=require 'mifa_seal'
local ChoiceView=require 'mifa_choice_view'
local Arena=require 'mifa_arena'
local function noop() end

local function exercise(order)
    local events,sync={},{}
    function y3.game:event(name,fn) events[name]=fn end
    y3.sync={onSync=function(name,fn) sync[name]=fn end}
    y3.player.get_by_id=function(id) return {get_id=function() return id end} end
    y3.game.set_object_color=noop
    local serial=0
    y3.unit={create_unit=function(_,_,p)
        serial=serial+1
        local u=unit(p:get_x(),p:get_y())
        u.id=serial
        function u:get_id() return self.id end
        function u:set_point(pos) self.p=pos end
        function u:replace_model(model) self.model=model end
        function u:get_model() return self.model end
        function u:add_state(name) self.flags[name]=true end
        u.set_name,u.set_scale,u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range=noop,noop,noop,noop,noop
        return u
    end}
    local f=fixture(false)
    local c,w=f.c,f.world
    c.set_autocast(false)
    w.layout.regions={spawn={x=0,y=0},event_west={x=-600,y=400,radius=350},event_east={x=600,y=400,radius=350}}
    w.layout.roads,w.layout.road_half_width={},0
    w.roster=function() return {1,2,3,4} end
    local heroes={}
    for seat=1,4 do
        heroes[seat]=f:hero(seat,seat*250-900,-1200)
        heroes[seat].player.get_id=function() return seat end
    end
    w.hero=function(id) return c.hero(id).unit end
    local g=Progression.new(w,c,{card_roll=function() return 0 end})
    local seal=Seal.new(w,c,true)
    w.on_objective_death=seal.on_death
    w.on_seal_success=g.on_seal_success
    w.on_hero_left=function(id)
        assert(heroes[id].departed,'combat must retire the seat before progression')
        g.leave_seat(id)
    end
    local frozen,resumptions=false,0
    local function freeze_world(value)
        frozen=value
        c.set_paused(value)
    end
    local function control(forced,all_down)
        local hold=Arena.update_choice_pause(g,frozen,forced==true,freeze_world,function() return all_down==true end)
        if not hold then f:step(1) end
        return hold
    end
    w.on_choices_resumed=function()
        assert(not g.paused() and frozen,'released an active batch or released twice')
        freeze_world(false)
        resumptions=resumptions+1
    end
    ChoiceView.new{snapshot=g.choice_state,submit=g.submit,record=w.record}
    local function message(source,msg,accepted,reason)
        sync.mifa_choice(msg,heroes[source].player)
        local e=f.events[#f.events]
        assert(e.event=='CHOICE_INPUT_SYNC' and tonumber(e.source)==source and e.reason==reason
            and tonumber(e.accepted)==(accepted and 1 or 0),'unexpected submission result: '..tostring(e.reason))
    end
    local function request(seat,option)
        local state=g.choice_state(seat)
        return {round=state.round,batch_id=state.batch_id,reward_id=assert(state.reward_id),option=option,origin='ui'}
    end
    local function wait_for(ids)
        local state=g.choice_state(1)
        assert(g.paused() and frozen and state.active and table.concat(state.waiting,',')==ids,'incorrect waiting seats')
    end
    local function leave(name)
        events[name](nil,{player=heroes[2].player})
    end

    seal.test_window(1,500)
    f:step(1);seal.before_combat()
    assert(seal.state().phase=='active' and #seal.state().targets==3)
    local opening=seal.state().targets
    for _,mark in ipairs(opening) do
        local actor=assert(mark.actor)
        heroes[1].unit.p=point(mark.x-30,mark.y)
        for _=1,3 do
            assert(c.cast(heroes[1],actor),'seal objective refused orb')
            f:step(1)
            seal.after_combat()
        end
        assert(actor.death_recorded and actor.last_kind=='spell')
    end
    assert(seal.state().phase=='success' and #f:records('SEAL_BREAK')==3 and #f:records('SEAL_END')==1)
    local battle_tick=f.t
    -- This real projectile is already in flight when the shared selection freezes the world.
    local pos=heroes[3].unit:get_point()
    local target=f:enemy(pos:get_x()+30,pos:get_y(),100)
    local shot=assert(c.cast(heroes[3],target))
    g.activate_pending()
    freeze_world(true)
    wait_for('1,2,3,4')
    local requests={}
    for seat=1,4 do
        local state=g.choice_state(seat)
        assert(state.kind=='event' and state.batch_id=='r1.EV_002' and state.offer_kind=='imprint')
        assert(#g.queue(seat)==1 and g.queue(seat)[1].id==state.reward_id)
        local has_orb=false
        for _,card in ipairs(state.choices) do if card.id=='AU_007' then has_orb=true end end
        assert(has_orb)
        requests[seat]=request(seat,'AU_007')
    end
    requests[2].seat=2 -- The production receiver binds the sender independently of payload fields.
    message(1,requests[2],false,'wrong_reward')
    if order=='selected_first' then
        message(2,requests[2],true,'applied');message(2,requests[2],true,'already_submitted')
    end
    local last_waiter=order=='pending_last' or order=='poll_last'
    if last_waiter then
        for _,seat in ipairs({4,1,3}) do message(seat,requests[seat],true,'applied') end
        wait_for('2')
    else
        wait_for(order=='selected_first' and '1,3,4' or '1,2,3,4')
    end
    assert(control()=='waiting')
    assert(f.t==battle_tick and not shot.resolved and target.unit:get_hp()==100)
    local clock=g.choice_state(1).clock
    if order=='poll_first' or order=='poll_last' then
        -- Native eligibility can go false before either of the two native notifications, then be read stale.
        heroes[2].player.is_alive=function() return false end
        if order=='poll_last' then
            assert(control(false,true)=='defeat' and g.choice_state(1).clock==clock and not shot.resolved)
            assert(not control() and f.t==battle_tick+1 and shot.resolved and target.unit:get_hp()==90,
                'the roster poll that clears the final waiter must run the battle step immediately')
        else
            assert(control()=='waiting' and f.t==battle_tick and not shot.resolved)
        end
        clock=clock+1
        heroes[2].player.is_alive=function() return true end
        message(2,requests[2],false,'offline')
    elseif order=='queued_attunement' then
        for _,seat in ipairs({1,2}) do
            for _=2,7 do assert(c.apply_upgrade(heroes[seat],'SP_003')) end
            assert(g.on_spell_level(seat,'SP_003',1,7))
        end
    end
    leave(order=='selected_first' and '玩家-掉线' or '玩家-离开游戏')
    leave('玩家-掉线');leave('玩家-离开游戏');g.leave_seat(2)
    assert(c.has_left(2) and #f:records('HERO_LEFT')==1 and #f:records('CHOICE_LEFT')==1 and #f:records('XP_REWARD_LEFT')==1)
    message(2,requests[2],false,'offline')
    if not last_waiter then
        wait_for('1,3,4');message(3,requests[3],true,'applied')
        wait_for('1,4');message(1,requests[1],true,'applied')
        wait_for('4');message(1,requests[1],true,'already_submitted')
        c.step();assert(not shot.resolved and f.t==battle_tick and resumptions==0)
        message(4,requests[4],true,'applied')
    end
    if order=='queued_attunement' then
        wait_for('1')
        local next_state=g.choice_state(1)
        assert(next_state.kind=='attune' and not g.choice_state(2).reward_id and resumptions==0)
        message(2,requests[2],false,'offline');message(1,requests[1],true,'already_submitted')
        c.step();assert(not shot.resolved)
        message(1,request(1,next_state.choices[1].id),true,'applied')
    end
    assert(not g.paused() and not frozen and resumptions==1 and g.choice_state(1).clock==clock)
    local distinct,counts={}, {0,0,0,0}
    for _,award in ipairs(f:records('CHOICE_APPLIED')) do
        if award.batch=='r1.EV_002' then
            assert(award.origin=='ui' and award.option=='AU_007' and not distinct[award.reward])
            distinct[award.reward]=true
            counts[tonumber(award.player)]=counts[tonumber(award.player)]+1
        end
    end
    local expected=order=='selected_first' and '1,1,1,1' or '1,0,1,1'
    assert(table.concat(counts,',')==expected)
    for seat=1,4 do assert((heroes[seat].build.AU_007 or 0)==counts[seat] and #g.queue(seat)==0) end
    if order~='poll_last' then assert(f.t==battle_tick and not control()) end
    assert(f.t==battle_tick+1 and shot.resolved and target.hits==1 and target.unit:get_hp()==90,'first resumed battle tick must land the held projectile')

    -- Open the next shared level with real XP; neither a replayed success nor a late departed sender restores its reward.
    g.on_seal_success{round=f.r,tick=f.t,event='EV_002'};g.activate_pending()
    assert(not g.paused() and #f:records('SEAL_REWARD_QUEUED')==4)
    local loc=heroes[1].unit:get_point()
    for n=1,2 do
        assert(g.on_enemy_death({id=500+n,kind='EN_005',team='enemy',round=f.r,life=1,death_recorded=true},loc:get_x(),loc:get_y()))
        for _=1,10 do f.t=f.t+1;g.step();if g.paused() then break end end
    end
    assert(g.choice_state(1).batch_id=='r1.level2' and table.concat(g.choice_state(1).waiting,',')=='1,3,4')
    assert(not g.choice_state(2).reward_id and #g.queue(2)==0)
    freeze_world(true)
    message(2,requests[2],false,'offline');message(1,requests[1],true,'already_submitted')
    for _,seat in ipairs({3,4}) do message(seat,request(seat,g.choice_state(seat).choices[1].id),true,'applied') end
    if order=='poll_last' then
        local before=f.t
        local remaining=g.choice_state(1).remaining_ticks
        assert(remaining==400)
        for _=1,remaining do assert(control()=='waiting' and f.t==before) end
        assert(not g.paused() and not frozen and f:records('CHOICE_APPLIED')[#f:records('CHOICE_APPLIED')].origin=='timeout')
        assert(control(true)=='waiting' and frozen and f.t==before)
        assert(control()=='waiting' and not frozen and f.t==before)
        assert(not control() and f.t==before+1)
    else
        message(1,request(1,g.choice_state(1).choices[1].id),true,'applied')
    end
    assert(not g.paused() and resumptions==1 and #f:records('XP_REWARD_QUEUED')==3)
    c.set_paused(false)
    print(('PASS seal_leave order=%s seal=%s next_level=1,0,1,1 freeze_clock=%d resume_tick=%d->%d resumed_hit_hp=%d'):format(
        order,expected,clock,battle_tick,battle_tick+1,target.unit:get_hp()))
end

for _,order in ipairs({'pending_last','selected_first','poll_first','queued_attunement','poll_last'}) do exercise(order) end
