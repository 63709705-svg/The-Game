-- A separate Lua VM runs each observer/configuration. The synchronized commands are identical.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Account=require 'mifa_account'
local Build=require 'mifa_spell_build'
local make_settings=assert(loadfile('playtest_assets/sync08_local_settings_fixture.lua'))()
local viewer=assert(math.tointeger(os.getenv('MIFA_SYNC08_VIEWER') or 1))
local swap=assert(math.tointeger(os.getenv('MIFA_SYNC08_SWAP') or 0))
assert((viewer==1 or viewer==2) and (swap==0 or swap==1))
local f=fixture(false)
local w,c=f.world,f.c
local seats,starts={1,2},{17,31}
local h={f:hero(1,0,0),f:hero(2,800,0)}
w.run,w.mode,w.managed_round='sync08','manual',true
w.roster=function() return seats end
w.hero=function(id) return h[id] and h[id].unit end
local function noop() end
local function copy(t)
    local out={}
    for k,v in pairs(t) do out[k]=v end
    return out
end
local function fields(data)
    local keys,parts={},{}
    for key in pairs(data) do keys[#keys+1]=key end
    table.sort(keys)
    for i,key in ipairs(keys) do parts[i]=key..'='..tostring(data[key]) end
    return table.concat(parts,' ')
end
local input_count,event_count=0,0
local function input(kind,seat,data)
    input_count=input_count+1
    print(('SYNC08_INPUT n=%d tick=%d kind=%s actor_seat=%d %s'):format(input_count,f.t,kind,seat,fields(data)))
end
-- Include every business field of the selected production events. Presentation diagnostics have
-- their own independent receipts, as they legitimately contain the local viewer or sound handle.
local authoritative={}
for name in ('TRAINING_PHASE ACCOUNT_OPERATION ACCOUNT_DEPART ROUND_INPUT_SYNC INPUT CAST_COMMITTED SPELL_CONTACT HIT_RESOLVED HIT_REJECTED HIT_DODGED DAMAGE_APPLIED UNIT_DIED TRAINING_KILL XP_ORB_DROP XP_ATTRACT XP_ATTRACT_LOST XP_PACE XP_PICKUP XP_TEAM XP_LEVEL XP_REWARD_QUEUED CHOICE_POOL CHOICE_RNG CHOICE_OFFER CHOICE_OPEN CHOICE_APPLIED CHOICE_CLOSE CHOICE_INPUT_SYNC GHOST_ENTER GHOST_EXIT PARTY_DEFEAT TRAINING_LOCK TRAINING_PAYLOAD TRAINING_SAVE_REQUEST TRAINING_SAVE'):gmatch('%S+') do
    authoritative[name]=true
end
local record=w.record
w.record=function(name,body)
    record(name,body)
    if authoritative[name] then
        event_count=event_count+1
        local details=body:gsub('%f[%w_]kind=', 'detail_kind='):gsub('%f[%w_]tick=', 'detail_tick=')
        print(('SYNC08_EVENT n=%d tick=%d kind=%s %s'):format(event_count,f.t,name,details))
    end
end
local function count(name) return #f:records(name) end
local callbacks,ack_packets={},{}
local current_sender,delivering_save=false,false
y3.player.get_by_id=function(id) return h[id] and h[id].player end
y3.player.with_local=function(fn)
    if delivering_save then
        -- Each submitted account belongs to a different endpoint. Only its matching callback in
        -- Training.send may put an ACK on the transport. Other local presentation always sees viewer.
        for _,id in ipairs(seats) do current_sender=id;fn(h[id].player) end
        current_sender=false
    else return fn(h[viewer].player) end
end
y3.sync={onSync=function(channel,fn) assert(not callbacks[channel]);callbacks[channel]=fn end,
    send=function(channel,data)
        assert(delivering_save and current_sender and channel=='mifa_training_save_ack')
        ack_packets[#ack_packets+1]={seat=current_sender,data=copy(data)}
    end}
local function receive(channel,id,data)
    input(channel,id,data)
    assert(callbacks[channel],channel)(data,h[id].player)
end
local ns='T'..('8'):rep(32)
local head=Account.key(ns)
local cached,uploaded,writes={{},{}},{{},{}},{0,0}
for _,id in ipairs(seats) do
    local p,u=h[id].player,h[id].unit
    p.handle=id
    function p:get_id() return id end
    function p:upload_save_data() uploaded[id]=copy(cached[id]) end
    u.handle=100+id
    function u:get_id() return self.handle end
    function u:get_key() return 200801 end
    function u:move_to_pos(pos) self.destination=pos end
    function u:stop() self.destination=nil end
end
y3.save_data={load_table=function(player,slot,realtime)
    assert(realtime and (slot==1 or slot==2))
    if slot==1 then return {} end
    local id=player:get_id()
    return setmetatable({},{__index=cached[id],__newindex=function(_,key,value)
        if key==head then writes[id]=writes[id]+1 end
        cached[id][key]=value
    end})
end}
GameAPI={get_random_int=function(low) return low end}
y3.point={create=w.point}
y3.ctimer={loop=noop}
y3.config={sync={}}
for _,id in ipairs(seats) do
    assert(Account.seed_legacy(h[id].player,ns,{balance=starts[id],rank=0,hunt_unlocked=false,paid={}}))
end
local settings=make_settings(w,viewer,swap)
w.feedback=settings.feedback
-- The native hero and ghost are distinct units. Only their local text widgets are SDK substitutes.
local label={}
for _,name in ipairs({'remove','set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color','set_text',
                      'set_intercepts_operations','set_absolute_pos'}) do label[name]=noop end
y3.ui.get_ui=function(p,name)
    assert(p==h[viewer].player and name=='GameHUD')
    return {create_child=function(_,kind) assert(kind=='TextLabel');return label end}
end
y3.ui.get_window_width=function() return 1600 end
y3.ui.get_window_height=function() return 900 end
GameAPI.get_ui_resolution_y=function() return 900 end
y3.game.set_object_color=noop
y3.unit={create_unit=function(owner,_,pos)
    local avatar=unit(pos:get_x(),pos:get_y())
    function avatar:get_id() return 200+owner:get_id() end
    function avatar:add_state(flag) self.flags[flag]=true end
    avatar.set_name,avatar.set_name_show_type,avatar.set_blood_bar_type,avatar.set_alert_range=noop,noop,noop,noop
    return avatar
end}
local ghost=require('mifa_ghost').new(w,c)
local growth=require('mifa_progression').new(w,c,{pace='tuned'})
local training
local function online(id) return h[id]~=nil end
local player=function(id) return h[id].player end
local account=require('mifa_account_session').new{profile_key=ns,roster=w.roster,online=online,player=player,
    hero=c.hero,stats=c.spell_stats,phase=function() return training.phase() end,round=w.round,record=w.record}
training=require('mifa_training').new{run=w.run,round=w.round,tick=w.tick,record=w.record,account=account,
    online=online,player=player,paused=growth.paused,growth=growth.state,last_choice_message=growth.last_choice_message,
    prepare=noop,start=noop,clean=function() growth.finish_round();ghost.reset();c.finish_round() end}
w.on_enemy_death=function(...) return Arena.enemy_died(training,nil,growth,...) end
w.on_hero_death=ghost.enter
w.on_defeat=function(message) assert(training.finish('loss',message)) end
require('mifa_choice_view').new{snapshot=growth.choice_state,submit=growth.submit,record=w.record,feedback=w.feedback}
require('mifa_training_view').new{snapshot=training.state,submit=training.request,record=w.record,feedback=w.feedback}
local movement=require('mifa_movement').new{mode=function() return w.mode end,hero=w.hero,roster=w.roster,tick=w.tick,round=w.round,record=w.record}
local function native_movement()
    for _,actor in ipairs(h) do
        local u=actor.unit
        if u.destination then
            local p=u:get_point()
            local dx,dy=u.destination:get_x()-p:get_x(),u.destination:get_y()-p:get_y()
            local distance=math.sqrt(dx*dx+dy*dy)
            local step=u:get_attr('移动速度')/Build.hz
            if distance<=step then u.p=u.destination;u.destination=nil
            else u.p=w.point(p:get_x()+step*dx/distance,p:get_y()+step*dy/distance) end
        end
    end
end
local function battle_tick()
    assert(not growth.paused() and training.phase()=='battle')
    f.t=f.t+1
    movement.step();native_movement();c.step();growth.step(true);growth.activate_pending()
    training.at_deadline()
end
training.initialize();training.control_step();training.control_step()
local camp=training.state(1)
assert(camp.can_start and not training.state(2).can_start)
local baseline=copy(writes)
for _,id in ipairs(seats) do assert(account.snapshot(id).profile.balance==starts[id]) end
settings.check('start')
receive('mifa_training_action',1,{action='start',round=f.r,attempt=0,origin='ui',
    token=table.concat({f.r,camp.match_id,camp.phase,camp.save_status,0},'/')})
c.set_autocast(false)
-- These packets already carry synchronized world headings. Native camera axes are used on the
-- sender before that boundary. No camera change may reinterpret the transmitted headings.
for _,id in ipairs(seats) do
    receive('mifa_move_intent',id,{round=f.r,epoch=0,seq=1,mask=id==1 and 8 or 2,heading=id==1 and 0 or 180,source='hardware'})
end
for _=1,3 do battle_tick() end
for _,id in ipairs(seats) do receive('mifa_move_intent',id,{round=f.r,epoch=0,seq=2,mask=0,heading=0,source='hardware'}) end
assert(count('INPUT')==4 and math.abs(h[1].unit.p:get_x()-15)<1e-8 and math.abs(h[2].unit.p:get_x()-785)<1e-8)
local kills={{1,'EN_005'},{2,'EN_005'},{1,'EN_005'},{1,'EN_001'}}
for index,k in ipairs(kills) do
    local id,kind=k[1],k[2]
    local p=h[id].unit:get_point()
    local x,y=p:get_x()+45,p:get_y()
    input('fixture_enemy',0,{enemy_kind=kind,hp=10,x=x,y=y})
    local enemy=c.register_enemy(unit(x,y),kind,10)
    input('spell_command',id,{spell='SP_003',target=enemy.id})
    local shot=assert(c.cast_spell(h[id],'SP_003',enemy))
    battle_tick()
    assert(enemy.death_recorded and enemy.unit:get_hp()==0 and enemy.hits==1 and shot.resolved)
    if index==1 then settings.check('kill') end
    for _=1,16 do
        if #growth.orbs()==0 then break end
        battle_tick()
    end
    assert(#growth.orbs()==0 and count('XP_PICKUP')==index)
end
assert(growth.paused() and growth.state().level==2 and growth.state().total==22)
settings.check('choice')
local choices={}
for _,id in ipairs(seats) do
    local s=growth.choice_state(id)
    local card=assert(s.choices[id])
    assert(s.batch_id=='r1.level2')
    choices[id]=card.id
    local packet={round=f.r,batch_id=s.batch_id,reward_id=s.reward_id,revision=s.revision,option=card.id,origin='ui'}
    receive('mifa_choice',id,packet)
    receive('mifa_choice',id,packet)
    local accepted=f:records('CHOICE_INPUT_SYNC')
    assert(accepted[#accepted-1].reason=='applied' and accepted[#accepted].reason=='already_submitted')
    assert(Build.bonus(h[id].build,card.id)>0)
end
assert(choices[1]~=choices[2] and count('CHOICE_APPLIED')==2 and not growth.paused())
-- Both seats remain eligible at party defeat. Each last blow is real synchronized melee damage.
for _,id in ipairs(seats) do
    battle_tick()
    local p=h[id].unit:get_point()
    local enemy=c.register_enemy(unit(p:get_x()+30,p:get_y()),'EN_001',30)
    input('enemy_melee',0,{source=enemy.id,target=id,hp=30,damage=200,radius=110})
    assert(c.melee(enemy,h[id],200,110) and h[id].unit:get_hp()==0 and ghost.unit(id))
    assert(ghost.finish_if_down()==(id==2))
end
assert(training.phase()=='confirm' and count('PARTY_DEFEAT')==1 and count('TRAINING_PAYLOAD')==2)
training.control_step()
assert(training.phase()=='saving')
delivering_save=true
training.control_step()
delivering_save=false
assert(#ack_packets==2 and ack_packets[1].seat==1 and ack_packets[2].seat==2)
for _,ack in ipairs(ack_packets) do
    assert(ack.data.match==camp.match_id and ack.data.status=='submitted' and ack.data.attempt==1)
    receive('mifa_training_save_ack',ack.seat,ack.data)
    receive('mifa_training_save_ack',ack.seat,ack.data)
end
training.control_step()
assert(training.phase()=='result' and training.state(1).can_return and count('TRAINING_SAVE')==2)
settings.check('result')
for _,id in ipairs(seats) do
    -- Dispose of the native slot cache. New store objects reload each owner's uploaded slot-2 data.
    cached[id]=copy(uploaded[id])
    local store=Account.open(h[id].player,nil,ns)
    local ok,_,p=store.load()
    local s=training.state(id)
    local result=s.result
    local want_personal=id==1 and 3 or 1
    assert(ok and p.revision==1 and p.balance==starts[id]+40 and p.last.match_id==camp.match_id)
    assert(s.save_status=='saved' and result.reward==40 and result.kills==4 and result.personal_kills==want_personal)
    assert(result.outcome=='loss' and result.reason=='all_down' and result.level==2 and result.total_xp==22 and writes[id]-baseline[id]==1)
    local replay_ok,replay,reloaded=store.settle(result)
    assert(replay_ok and replay=='already_present' and reloaded.balance==p.balance and writes[id]-baseline[id]==1)
    print(('SYNC08_RESULT seat=%d tick=%d match=%s outcome=%s reward=%d kills=%d personal_kills=%d xp=%d total_xp=%d level=%d choice=%s balance_before=%d balance=%d revision=%d head_writes=1 save=%s replay=%s x=%.3f y=%.3f')
        :format(id,f.t,camp.match_id,result.outcome,result.reward,result.kills,result.personal_kills,result.xp,result.total_xp,
            result.level,choices[id],starts[id],p.balance,p.revision,s.save_status,replay,h[id].unit.p:get_x(),h[id].unit.p:get_y()))
end
print(('SYNC08_REPLAY PASS inputs=%d events=%d seats=2 tick=%d'):format(input_count,event_count,f.t))
