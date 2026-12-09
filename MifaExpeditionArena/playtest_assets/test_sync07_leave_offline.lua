-- EV_004 and a naturally scheduled OB_014 are both live when the last players leave.
-- The test drives the production Y3 event receivers with offline SDK objects.
local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Training=require 'mifa_training'
local FireRite=require 'mifa_fire_rite'
local Chest=require 'mifa_relic_chest'
local Ghost=require 'mifa_ghost'
local Rescue=require 'mifa_rescue'
local Seal=require 'mifa_seal'
local function noop() end
local seats={1,2,3,4}
local native_fx=y3.particle.create

local function run(earned)
    local scenario=earned and 'earned' or 'before'
    local leave,sync={},{}
    function y3.game:event(name,handler) leave[name]=handler end
    y3.sync={onSync=function(name,handler) sync[name]=handler end}
    local f,h,ai,g=room(true,{pace='tuned',card_roll=function(low) return low end})
    local w,c=f.world,f.c
    w.run='sync07'..scenario
    w.layout=require 'mifa_map_layout'
    w.managed_round=true
    w.roster=function() return seats end
    w.hero=function(id) local a=c.hero(id);return a and not a.departed and a.unit end
    local function online(id) return h[id] and not c.has_left(id) and h[id].player:is_alive() or false end
    for _,id in ipairs(seats) do h[id].player.get_id=function() return id end end
    local units,marks={},{}
    local make=y3.unit.create_unit
    y3.unit.create_unit=function(...)
        local u=make(...)
        function u:set_point(p) self.p=p end
        u.set_scale=noop
        units[#units+1]=u
        return u
    end
    y3.particle.create=function(options)
        local fx=native_fx(options)
        if options.type==101743 or options.type==100237 then marks[#marks+1]=fx end
        return fx
    end
    local function alive(list,check)
        local n=0
        for _,item in ipairs(list) do if check(item) then n=n+1 end end
        return n
    end
    local function native_objects() return alive(units,function(u) return u:is_exist() end) end
    local function markers() return alive(marks,function(fx) return fx.alive end) end
    local ghost,rescue=Ghost.new(w,c),Rescue.new(w,c)
    local seal=Seal.new(w,c)
    local rite,chest=FireRite.new(w,c),Chest.new(w,c)
    w.chest,w.choice_paused,w.all_heroes_down=chest,g.paused,ghost.all_down
    local training
    local backend=require('mifa_natural_party_check').room_accounts()
    local namespace='T'..('b'):rep(32)..'S07'
    local account=Session.new{profile_key=namespace,backend=backend,roster=w.roster,round=w.round,online=online,
        player=function(id) return h[id].player end,hero=c.hero,stats=c.spell_stats,phase=function() return training.phase() end,record=w.record}
    local frozen=false
    local function freeze(value) frozen=value;c.set_paused(value) end
    w.on_choices_resumed=function() if frozen and not ghost.all_down() then freeze(false) end end
    w.on_hero_left=function(id)
        rescue.leave(id);ghost.release(h[id],'left');g.leave_seat(id)
    end
    w.on_enemy_death=function(...) return Arena.enemy_died(training,rite,g,...) end
    w.on_quest_event=account.quest_event
    local success
    w.on_fire_rite_success=function(fact) success=fact;g.on_event_success(fact) end
    w.on_chest_open=g.on_chest_open
    w.round_ended=function() return ghost.ended() or training.phase()~='battle' end
    w.on_defeat=function(message) assert(training.finish('loss',message)) end
    local presentation={clear=noop,reset=noop,set_paused=noop}
    local clean_calls=0
    training=Training.new{run=w.run,round=w.round,tick=w.tick,record=w.record,online=online,
        player=function(id) return h[id].player end,account=account,expedition=w.expedition,
        paused=g.paused,growth=g.state,last_choice_message=g.last_choice_message,prepare=noop,
        start=function() rite.start_round(w.expedition.population());w.expedition.step(0) end,
        clean=function()
            clean_calls=clean_calls+1
            Arena.clean_round{feedback=presentation,freeze_world=freeze,movement=presentation,seal=seal,seal_view=presentation,
                chest=chest,fire_rite=rite,enemies=ai,growth=g,rescue=rescue,rescue_view=presentation,growth_view=presentation,
                choice_view=presentation,ghost=ghost,combat=c,element_view=presentation}
        end}
    require('mifa_choice_view').new{snapshot=g.choice_state,submit=g.submit,record=w.record}
    training.initialize();training.control_step();training.control_step()
    assert(training.request(1,f.r,'start',0))
    local peak={units=0,enemies=0,markers=0,drops=0,queues=0}
    local active_cap=w.expedition.parameters(w.expedition.rite_deadline).cap
    local function queues()
        local n=0
        for _,id in ipairs(seats) do n=n+#g.queue(id) end
        return n
    end
    local function measure()
        assert(#ai.targets()<=ai.cap(),'ordinary enemies exceeded the current population cap')
        peak.units=math.max(peak.units,native_objects())
        peak.enemies=math.max(peak.enemies,#ai.targets())
        peak.markers=math.max(peak.markers,markers())
        peak.drops=math.max(peak.drops,#g.orbs())
        peak.queues=math.max(peak.queues,queues())
    end
    local function pulse()
        training.control_step()
        if training.phase()~='battle' then return end
        if Arena.update_choice_pause(g,frozen,false,freeze,ghost.finish_if_down) then return end
        f.t=f.t+1
        chest.before_combat();rite.before_combat()
        ai.step(f.t);c.step()
        if ghost.finish_if_down() then return end
        chest.after_combat();rite.after_combat();g.step(true);rescue.step();g.activate_pending()
        freeze(g.paused())
        measure()
    end
    -- The authored field director continues choosing its regular spawn slots. Freeze hostile movement
    -- to make only the explicit last spell determine the result, independently of pathfinding.
    ai.set_ai(false)
    f.t=w.expedition.rite_start-1
    pulse()
    local opened=rite.state()
    assert(opened.phase=='active' and opened.participants==4 and opened.total==8)
    local center=assert(opened.center)
    local box=assert(chest.target())
    assert(box.source=='natural' and #f:records('CHEST_SPAWN')==1 and markers()==17)
    for _,id in ipairs(seats) do h[id].unit.p=w.point(center.x-700,center.y+160*(id-1)) end
    local function victim()
        local actor=assert(ai.spawn(center.x,center.y,{kind='EN_001',fixture=true,hp=1,stationary=true}))
        measure()
        return actor
    end
    local function cast(v)
        local home=h[1].unit.p
        h[1].unit.p=w.point(center.x-30,center.y)
        local shot=assert(c.cast(h[1],v))
        h[1].unit.p=home
        return shot
    end
    local previous
    for n=1,7 do
        previous=victim();cast(previous);pulse()
        assert(previous.death_recorded and rite.state().collected==n and #g.orbs()==n)
    end
    local last=victim()
    f.t=opened.deadline-1
    local previous_drop=assert(previous.xp_orb_id)
    local _,prior_replay=w.on_enemy_death(previous,center.x,center.y,previous.death_message_id)
    assert(prior_replay=='already_dropped' and #g.orbs()==7 and #f:records('FIRE_RITE_KILL')==7)
    local request,countdown
    if earned then
        cast(last);pulse()
        assert(f.t==opened.deadline and last.death_recorded and rite.state().phase=='success' and success)
        assert(#f:records('FIRE_RITE_KILL')==8 and #g.orbs()==8 and queues()==4)
        local s=g.choice_state(1)
        countdown=s.remaining_ticks
        assert(s.event=='EV_004' and countdown==400 and #s.waiting==4)
        for _,id in ipairs(seats) do
            local state=g.choice_state(id)
            assert(#g.queue(id)==1 and g.queue(id)[1].id==state.reward_id)
        end
        request={round=f.r,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,option=s.choices[1].id,origin='ui'}
        sync.mifa_choice(request,h[1].player);sync.mifa_choice(request,h[1].player)
        local inputs=f:records('CHOICE_INPUT_SYNC')
        assert(inputs[#inputs-1].reason=='applied' and inputs[#inputs].reason=='already_submitted')
        assert(#f:records('CHOICE_APPLIED')==1 and #g.choice_state(2).waiting==3)
        g.on_event_success(success);g.activate_pending()
        assert(#f:records('FIRE_RITE_REWARD_QUEUED')==4 and #g.orbs()==8)
    else
        countdown=opened.deadline-f.t
        assert(rite.state().phase=='active' and countdown==1 and queues()==0 and last.unit:is_alive())
    end
    local lock_tick=f.t
    for _,id in ipairs(seats) do
        local event=id%2==0 and '玩家-掉线' or '玩家-离开游戏'
        leave[event](nil,{player=h[id].player})
        leave['玩家-离开游戏'](nil,{player=h[id].player})
        leave['玩家-掉线'](nil,{player=h[id].player})
        assert(c.has_left(id) and h[id].departed and w.expedition.population()==4-id)
    end
    assert(ghost.all_down() and #f:records('HERO_LEFT')==4 and not c.cast(h[1],last))
    pulse()
    assert(f.t==opened.deadline and training.phase()=='confirm' and clean_calls==1)
    local ends,locks=f:records('FIRE_RITE_END'),f:records('TRAINING_LOCK')
    assert(#ends==1 and ends[1].outcome==(earned and 'success' or 'round_ended') and tonumber(ends[1].collected)==(earned and 8 or 7))
    assert(#locks==1 and locks[1].outcome=='loss' and locks[1].parent_message_id=='party.defeat')
    assert(#f:records('PARTY_DEFEAT')==1 and f:records('PARTY_DEFEAT')[1].left=='4')
    assert(#f:records('CHEST_END')==1 and f:records('CHEST_END')[1].outcome=='round_ended' and not box.unit:is_exist())
    assert(queues()==0 and not g.paused() and g.choice_state(1).remaining_ticks==0 and #g.orbs()==0)
    assert(rite.state().phase=='cleared' and not rite.state().center and #rite.state().targets==0 and markers()==0)
    assert(not chest.target() and chest.state().pending==0 and #ai.targets()==0 and #c.enemies()==0 and native_objects()==0)
    for _,id in ipairs(seats) do assert(not h[id].unit:is_exist()) end
    local spawn_events=#f:records('EXPEDITION_SPAWN')
    assert(spawn_events>0 and peak.markers==17 and peak.enemies>0 and peak.drops==(earned and 8 or 7))
    local natural_spawns=0
    for _,row in ipairs(f:records('EXPEDITION_SPAWN')) do if tonumber(row.actor)>0 then natural_spawns=natural_spawns+1 end end
    assert(natural_spawns>0,'director accepted no natural spawn')
    local _,old_death=w.on_enemy_death(previous,center.x,center.y,previous.death_message_id)
    assert(old_death=='round_ended' and not g.try_pickup(previous_drop,1))
    if success then g.on_event_success(success) end
    if request then
        sync.mifa_choice(request,h[1].player)
        local inputs=f:records('CHOICE_INPUT_SYNC')
        assert(inputs[#inputs].accepted=='0' and inputs[#inputs].reason=='round_ended')
    end
    assert(not chest.hit(box,last,'late',1,f.r) and not training.finish('loss','party.defeat'))
    -- Delayed SDK calls and another scheduled chest period cannot revive the old field.
    for _,id in ipairs(seats) do leave['玩家-掉线'](nil,{player=h[id].player}) end
    for _=1,401 do pulse() end
    assert(training.phase()=='result' and #f:records('HERO_LEFT')==4 and #f:records('TRAINING_LOCK')==1)
    assert(#f:records('TRAINING_PAYLOAD')==0 and #f:records('TRAINING_SAVE_REQUEST')==0)
    assert(#f:records('FIRE_RITE_REWARD_QUEUED')==(earned and 4 or 0) and #f:records('CHOICE_APPLIED')==(earned and 1 or 0))
    for _,id in ipairs(seats) do
        local ok,_,p=Account.open(h[id].player,backend,namespace).load()
        assert(ok and p.balance==0 and p.revision==0 and not training.state(id).result)
    end
    assert(f.t==opened.deadline and #f:records('EXPEDITION_SPAWN')==spawn_events and native_objects()==0 and queues()==0)
    print(('SYNC07_LEAVE_CAP case=%s party_cap=%d peak_live=%d live_after=%d clean_calls=%d'):format(scenario,active_cap,peak.enemies,#ai.targets(),clean_calls))
    print(('SYNC07_LEAVE case=%s leave_tick=%d lock_tick=%d event=%s collected=%s/%s choice_or_event_ticks=%d old_box=%s old_drop=%s old_unit=%d peak_units=%d peak_enemies=%d peak_event_fx=%d peak_drops=%d peak_queues=%d natural_spawns=%d ended=1 left=4 rewards=%d applied=%d saved=0 balance=0,0,0,0 alive_units=%d event_fx=%d drops=%d queues=%d post_control=401 prior_death=%s late_death=%s choice_replay=%s')
        :format(scenario,lock_tick,f.t,ends[1].outcome,ends[1].collected,ends[1].total,countdown,box.id,previous_drop,last.id,
            peak.units,peak.enemies,peak.markers,peak.drops,peak.queues,natural_spawns,#f:records('FIRE_RITE_REWARD_QUEUED'),
            #f:records('CHOICE_APPLIED'),native_objects(),markers(),#g.orbs(),queues(),prior_replay,old_death,request and 'already_submitted/round_ended' or 'none'))
end
run(false)
run(true)
print('SYNC07_LEAVE PASS')
