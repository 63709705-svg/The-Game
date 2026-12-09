-- Four seats, real combat death/rebirth, seal payout and the arena's production pause gate.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Ghost=require 'mifa_ghost'
local Rescue=require 'mifa_rescue'
local Progression=require 'mifa_progression'
local Seal=require 'mifa_seal'
local function noop() end

local function exercise(order)
    local events={}
    function y3.game:event(name,action) events[name]=action end
    y3.game.set_object_color=noop
    y3.player.get_by_id=function(id) return {get_id=function() return id end} end
    local serial=0
    local function native_unit(u)
        serial=serial+1
        u.id=serial
        function u:get_id() return self.id end
        function u:get_key() return 200801 end
        function u:set_point(p) self.p=p end
        function u:reborn(p) self.p=p;self.hp=self:get_attr('最大生命') end
        function u:add_state(name) self.flags[name]=true end
        function u:remove_state(name) self.flags[name]=nil end
        function u:replace_model(model) self.model=model end
        function u:get_model() return self.model end
        u.set_name,u.set_scale,u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range=noop,noop,noop,noop,noop
        return u
    end
    y3.unit={create_unit=function(_,_,p) return native_unit(unit(p:get_x(),p:get_y())) end}
    local f=fixture(false)
    local w,c=f.world,f.c
    c.set_autocast(false)
    w.layout.regions={spawn={x=0,y=0},event_west={x=-600,y=400,radius=350},event_east={x=600,y=400,radius=350}}
    w.layout.roads,w.layout.road_half_width={},0
    w.roster=function() return {1,2,3,4} end
    local heroes={}
    for id,x in ipairs({0,100,-100,1000}) do
        heroes[id]=f:hero(id,x,-1200)
        native_unit(heroes[id].unit)
        heroes[id].player.get_id=function() return id end
    end
    local ghost,rescue=Ghost.new(w,c),Rescue.new(w,c)
    local growth=Progression.new(w,c)
    local seal=Seal.new(w,c,true)
    w.hero=function(id) return ghost.unit(id) or heroes[id].unit end
    w.on_hero_death=ghost.enter
    w.on_hero_revive=function(h) rescue.on_revive(h.id);ghost.release(h,'revived') end
    w.on_hero_left=function(id)
        rescue.leave(id)
        ghost.release(heroes[id],'left')
        growth.leave_seat(id)
    end
    w.on_objective_death,w.on_seal_success=seal.on_death,growth.on_seal_success
    local frozen=false
    local function freeze(value) frozen=value;c.set_paused(value) end
    w.on_choices_resumed=function() if not ghost.all_down() then freeze(false) end end
    local function step()
        local hold=Arena.update_choice_pause(growth,frozen,false,freeze,ghost.finish_if_down)
        if hold then return hold end
        f.t=f.t+1
        rescue.expire_shields()
        seal.before_combat()
        c.step()
        assert(not ghost.finish_if_down())
        seal.after_combat()
        growth.step(true)
        rescue.step()
        growth.activate_pending()
        freeze(growth.paused())
    end
    local function mark_progress()
        return assert(rescue.state().targets[1]).progress
    end
    local function leave()
        events['玩家-掉线'](nil,{player=heroes[2].player})
    end

    seal.test_window(1,500)
    local enemy=f:enemy(15,-1200)
    assert(c.melee(enemy,heroes[1],200,100))
    local avatar=assert(ghost.unit(1))
    assert(not step())
    local marks=seal.state().targets
    assert(#marks==3 and mark_progress()==1)
    local shooter=heroes[4]
    for i,mark in ipairs(marks) do
        shooter.unit.p=point(mark.x-30,mark.y)
        for _=1,(i==3 and 2 or 3) do
            assert(c.cast(shooter,mark.actor))
            assert(not step())
        end
    end
    while f.t<58 do assert(not step()) end
    assert(mark_progress()==58 and rescue.state().targets[1].helpers==2 and not growth.paused())
    -- P3 can step out before the seal breaks. During selection, everyone stays frozen.
    if order~='helper_stays' then heroes[3].unit.p=point(-400,-1200) end
    assert(c.cast(shooter,marks[3].actor))
    assert(not step() and mark_progress()==59 and frozen and growth.paused())
    assert(rescue.state().targets[1].helpers==(order=='helper_stays' and 2 or 1))
    assert(#f:records('SEAL_BREAK')==3 and seal.state().phase=='success')
    local batch=growth.choice_state(2).batch_id
    local function choose(id)
        local state=growth.choice_state(id)
        assert(state.batch_id==batch and state.kind=='event')
        return growth.submit(id,f.r,batch,state.reward_id,'AU_007','ui')
    end
    local pending=growth.choice_state(2).reward_id
    for _=1,4 do assert(step()=='waiting' and mark_progress()==59 and f.t==59 and rescue.state().remaining==2) end
    assert(choose(1) and choose(3))
    if order=='status_rebounds' then
        heroes[2].player.is_alive=function() return false end
        assert(step()=='waiting' and mark_progress()==59)
        assert(table.concat(growth.choice_state(1).waiting,',')=='4')
        heroes[2].player.is_alive=function() return true end
        assert(choose(4))
    else
        assert(choose(4) and table.concat(growth.choice_state(1).waiting,',')=='2')
        leave()
    end
    assert(not growth.paused() and not frozen and f.t==59)
    local ok,why=growth.submit(2,f.r,batch,pending,'AU_007','ui')
    assert(not ok and why=='offline' and #f:records('CHOICE_APPLIED')==3)
    assert(not step() and f.t==60)
    local rescued=(order=='helper_stays')
    if rescued then
        assert(heroes[1].life==2 and heroes[1].unit:get_hp()==50 and not ghost.unit(1) and not avatar:is_exist())
        assert(rescue.state().remaining==1 and #f:records('RESCUE_COMPLETE')==1 and heroes[1].unit:has_state('无敌'))
        local done=f:records('RESCUE_COMPLETE')[1]
        assert(done.tick==60 and tonumber(done.helpers)==1 and tonumber(done.shield_until)==80)
        for _=1,19 do assert(not step()) end
        assert(heroes[1].unit:has_state('无敌') and not c.melee(enemy,heroes[1],6,100))
        assert(not step() and f.t==80 and not heroes[1].unit:has_state('无敌'))
        assert(c.melee(enemy,heroes[1],6,100) and heroes[1].unit:get_hp()==44)
    else
        assert(heroes[1].life==1 and ghost.unit(1)==avatar and rescue.state().remaining==2,
            'an offline helper contributed after the seal closed: '..order)
        assert(mark_progress()==0 and #f:records('RESCUE_COMPLETE')==0)
        local interruption=f:records('RESCUE_INTERRUPTED')
        assert(#interruption==1 and interruption[1].reason=='empty' and tonumber(interruption[1].progress)==59)
    end
    if order=='status_rebounds' then
        assert(heroes[2].departed and not c.has_left(2) and not c.alive(heroes[2]),
            'a roster poll retires this round before a native leave confirms future rounds')
    end
    leave();leave()
    assert(#f:records('CHOICE_LEFT')==1 and #f:records('HERO_LEFT')==1 and c.has_left(2))
    print(('PASS rescue_seal_leave order=%s freeze=59/60 resumed_tick=60 revives=%d remaining=%d shield_end=%s'):format(
        order,#f:records('RESCUE_COMPLETE'),rescue.state().remaining,rescued and '80' or 'none'))
end
for _,order in ipairs({'helper_stays','ring_empty','status_rebounds'}) do exercise(order) end
