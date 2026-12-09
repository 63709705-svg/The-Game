-- Real combat, progression, synchronized input receivers, round controller and account encoder.
-- Only Y3 units, local transport, rendering and save slots are supplied by the offline fixture.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local json=require 'y3.tools.json'
local replay=os.getenv('MIFA_CHAIN_MODE')~='control'
local disk_file=os.getenv('MIFA_CHAIN_SLOT')
local world_key='sync03'
local namespace='T'..string.rep('3',32)
local head=Account.key(namespace)
local f=fixture(false)
local c,world=f.c,f.world
world.run=world_key
world.managed_round=true
local noop=function() end
local function copy(t)
    local result={}
    for k,v in pairs(t) do result[k]=v end
    return result
end
local callbacks,acks={},{}
local cache,disk,writes={}, {}, 0
local player={get_id=function() return 1 end,is_alive=function() return true end}
function player:upload_save_data() disk=copy(cache) end
y3.save_data={load_table=function(p,slot,realtime)
    assert(p==player and realtime)
    if slot==1 then return {} end
    assert(slot==2)
    return setmetatable({},{__index=cache,__newindex=function(_,k,v)
        if k==head then writes=writes+1 end
        cache[k]=v
    end})
end}
if os.getenv('MIFA_CHAIN_MODE')=='cold' then
    local file=assert(io.open(assert(disk_file),'rb'))
    local saved=json.decode(file:read('a'))
    file:close()
    cache,disk=copy(saved.slot),copy(saved.slot)
    local store=Account.open(player,nil,namespace)
    local ok,status,p=store.load()
    assert(ok and p.balance==40 and p.revision==1 and p.last.match_id==saved.payload.match_id)
    ok,status,p=store.settle(saved.payload)
    assert(ok and status=='already_present' and p.balance==40 and p.revision==1 and writes==0)
    print('COLD_REPLAY match='..p.last.match_id..' status='..status..' balance=40 revision=1 new_head_writes=0')
    return
end
y3.sync={onSync=function(channel,fn) callbacks[channel]=fn end,send=function(channel,msg)
    assert(channel=='mifa_training_save_ack');acks[#acks+1]=copy(msg)
end}
local local_input=true
y3.player.with_local=function(fn) if local_input then fn(player) end end
GameAPI={get_random_int=function(low) return low end}
arg=arg or {}
local hero=f:hero(1)
hero.player=player
hero.unit.get_key=function() return 1 end
hero.unit.get_id=function() return 101 end
local function avatar()
    local u=unit(0,0)
    u.set_name,u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range,u.add_state=noop,noop,noop,noop,noop
    u.get_id=function() return 102 end
    return u
end
y3.unit={create_unit=avatar}
y3.game.set_object_color=noop
local Arena=require 'mifa_arena'
local Build=require 'mifa_spell_build'
local growth=require('mifa_progression').new(world,c,{pace='tuned',card_roll=function(low) return low end})
local ghost=require('mifa_ghost').new(world,c)
local training
local account=require('mifa_account_session').new{
    roster=function() return {1} end,online=function(seat) return seat==1 end,
    player=function() return player end,hero=c.hero,stats=function(h) return Build.stats(h.build) end,
    phase=function() return training.phase() end,round=world.round,record=world.record,profile_key=namespace,
}
training=require('mifa_training').new{
    run=world.run,round=world.round,tick=world.tick,record=world.record,account=account,
    online=function(id) return id==1 end,player=function() return player end,
    paused=growth.paused,growth=growth.state,last_choice_message=growth.last_choice_message,
    prepare=function() cache=copy(disk) end,start=noop,clean=function() growth.finish_round();c.finish_round() end,
}
world.on_enemy_death=function(...) return Arena.enemy_died(training,nil,growth,...) end
world.on_hero_death=ghost.enter
world.on_defeat=function(msg) assert(training.finish('loss',msg)) end
require('mifa_choice_view').new{snapshot=growth.choice_state,submit=growth.submit,record=world.record}
require('mifa_training_view').new{snapshot=training.state,submit=training.request,record=world.record}
training.initialize()
training.control_step();training.control_step()
local camp=training.state(1)
assert(camp.can_start and account.snapshot(1).profile.balance==0)
callbacks.mifa_training_action({action='start',round=f.r,attempt=0,origin='ui',
    token=table.concat({f.r,camp.match_id,camp.phase,camp.save_status,0},'/')},player)
assert(training.phase()=='battle')
c.set_autocast(false)
local function count(kind) return #f:records(kind) end
local function event(kind)
    local events=f:records(kind)
    local last=assert(events[#events],kind)
    return last
end
local function kill(kind,x)
    local victim=c.register_enemy(unit(x,0),kind,10)
    local shot=assert(c.cast_spell(hero,'SP_003',victim))
    for _=1,12 do
        f:step(1)
        if victim.death_recorded then break end
    end
    assert(victim.unit:get_hp()==0 and victim.hits==1 and victim.deaths==1)
    return victim,shot
end
local function collect(orb)
    -- Advance the ordinary pickup/flight controller. The native unit's position is the only input.
    hero.unit.p=world.point(orb.x,orb.y)
    f.t=f.t+1
    growth.step(true)
    growth.activate_pending()
    for _=1,12 do
        if #growth.orbs()==0 then break end
        f.t=f.t+1;growth.step(true);growth.activate_pending()
    end
    assert(#growth.orbs()==0)
    hero.unit.p=world.point(0,0)
end
-- Three earlier ordinary kills supply 18 genuine XP against the current 22 XP threshold.
for _=1,3 do kill('EN_005',45);collect(assert(growth.orbs()[1])) end
assert(growth.state().xp==18 and growth.state().threshold==22 and count('CHOICE_APPLIED')==0)
local victim,shot=kill('EN_001',45)
local orb=assert(growth.orbs()[1])
local dmg_key=event('DAMAGE_APPLIED').key
local function replay_death()
    local detached={team=victim.team,id=victim.id,round=victim.round,life=victim.life,kind=victim.kind,
        last_source=victim.last_source,death_recorded=true,death_message_id=victim.death_message_id}
    local result,reason=world.on_enemy_death(detached,45,0,victim.death_message_id)
    assert(not result and reason=='already_dropped',tostring(reason))
end
if replay then
    local ok,why=c.resolve(dmg_key,'spell',hero,victim,10)
    assert(not ok and why=='duplicate',tostring(why))
    replay_death()
    assert(#growth.orbs()==1 and victim.unit:get_hp()==0 and victim.hits==1 and victim.deaths==1 and count('TRAINING_KILL')==4)
    print('REPLAY damage='..dmg_key..' reason='..why..' target_hp=0 actual_hits=1 death_count=1 drops_after_repeat=1')
end
collect(orb)
assert(growth.state().level==2 and growth.state().xp==0 and growth.state().total==22)
if replay then
    replay_death()
    assert(not growth.try_pickup(orb.id,1) and #growth.orbs()==0 and growth.state().total==22 and count('TRAINING_KILL')==4)
    print('REPLAY drop_after_pickup=already_dropped pickups_per_shard=1 total_xp=22')
end
local offer=growth.choice_state(1)
local card=assert(offer.choices[1])
local packet={round=offer.round,batch_id=offer.batch_id,reward_id=offer.reward_id,
    revision=offer.revision,option=card.id,origin='ui'}
callbacks.mifa_choice(copy(packet),player)
assert(count('CHOICE_APPLIED')==1 and event('CHOICE_INPUT_SYNC').reason=='applied')
local bonus=Build.bonus(hero.build,card.id)
assert(bonus>0 and tonumber(event('CHOICE_APPLIED').delta)>0)
if replay then
    callbacks.mifa_choice(copy(packet),player)
    assert(event('CHOICE_INPUT_SYNC').reason=='already_submitted' and count('CHOICE_APPLIED')==1 and Build.bonus(hero.build,card.id)==bonus)
    print('REPLAY option='..card.id..' reward='..packet.reward_id..' status=already_submitted build_changes=1 retained_bonus='..bonus)
end
for _=1,3 do growth.control_step() end
assert(not growth.paused())
local monster=f:enemy(30,0)
f.t=f.t+1
-- Disable presentation alone during ghost creation; the real melee, ghost and defeat controllers run.
local_input=false
assert(c.melee(monster,hero,10000,110))
assert(ghost.finish_if_down())
local_input=true
assert(training.phase()=='confirm' and not training.finish('loss'))
local payload=training.state(1).result
assert(payload.kills==4 and payload.personal_kills==4 and payload.level==2 and payload.total_xp==22 and payload.reward==40)
training.control_step();training.control_step()
assert(#acks==1 and acks[1].status=='submitted')
callbacks.mifa_training_save_ack(copy(acks[1]),player)
if replay then
    callbacks.mifa_training_save_ack(copy(acks[1]),player)
    local ok,status=account.settle(1,copy(payload))
    assert(ok and status=='already_present' and writes==1)
    print('REPLAY settlement='..payload.match_id..' status='..status..' ack_accepts='..count('TRAINING_SAVE')..' balance=40 revision=1')
end
training.control_step()
assert(training.phase()=='result' and training.state(1).can_return and count('TRAINING_SAVE')==1 and writes==1)
local loaded,status,p=Account.open(player,nil,namespace).load()
assert(loaded and p.balance==40 and p.revision==1 and p.last.match_id==camp.match_id and disk[head]==cache[head])
if disk_file then
    local file=assert(io.open(disk_file,'wb'))
    file:write(json.encode{slot=disk,head_key=head,payload=payload});file:close()
end

local nodes,position={},{}
for i,e in ipairs(f.events) do
    if e.message_id then
        assert(e.match_id==camp.match_id and not nodes[e.message_id],'duplicate event '..e.message_id)
        nodes[e.message_id],position[e.message_id]=e,i
    end
end
local function ancestor(child,parent,field)
    field=field or 'parent_message_id'
    assert(child[field]==parent.message_id,child.event..' expected '..field..'='..tostring(parent.message_id))
    assert(position[parent.message_id]<position[child.message_id] and parent.tick<=child.tick,'inverted event order')
end
local function find(kind,id)
    local e=assert(nodes[id],kind..' absent: '..tostring(id))
    assert(e.event==kind,e.event..' / '..kind)
    return e
end
local cast=find('CAST_COMMITTED','cast.'..shot.key)
local hit=find('HIT_RESOLVED','hit.'..dmg_key)
local damage=find('DAMAGE_APPLIED','damage.'..dmg_key)
local death=find('UNIT_DIED',victim.death_message_id)
local steps={cast,hit,damage,death}
for _,name in ipairs({'XP_ORB_DROP','XP_PICKUP','XP_TEAM','XP_LEVEL','XP_REWARD_QUEUED','CHOICE_APPLIED'}) do
    steps[#steps+1]=event(name)
end
for i=2,#steps do ancestor(steps[i],steps[i-1]) end
local kill_count=event('TRAINING_KILL')
local lock,settlement=event('TRAINING_LOCK'),event('TRAINING_PAYLOAD')
ancestor(kill_count,death)
ancestor(lock,kill_count,'last_kill_message_id')
ancestor(lock,event('PARTY_DEFEAT'))
ancestor(settlement,steps[#steps],'last_choice_message_id')
ancestor(settlement,lock)
local save=event('TRAINING_SAVE_REQUEST')
local credit=find('ACCOUNT_OPERATION','credit.p1')
local ack=event('TRAINING_SAVE')
ancestor(save,settlement);ancestor(credit,save);ancestor(ack,credit)
for _,e in ipairs({kill_count,event('PARTY_DEFEAT'),lock,settlement,save,credit,ack}) do steps[#steps+1]=e end
table.sort(steps,function(a,b) return position[a.message_id]<position[b.message_id] end)
for _,e in ipairs(steps) do
    print(('TRACE match=%s tick=%d event=%s message_id=%s parent_message_id=%s last_kill=%s last_choice=%s')
        :format(e.match_id,e.tick,e.event,e.message_id,e.parent_message_id,e.last_kill_message_id or '-',e.last_choice_message_id or '-'))
end
local trace_file=os.getenv('MIFA_CHAIN_TRACE')
if trace_file then
    local file=assert(io.open(trace_file,'wb'))
    file:write(json.encode(f.events));file:close()
end
print(('STATE match=%s target=%d spell=SP_003 hp_before=10 hp_after=%d hits=%d kills=%d xp_before=18 total_xp=%d level=%d choice=%s applied=%d balance=%d revision=%d head_writes=%d')
    :format(camp.match_id,victim.id,victim.unit:get_hp(),victim.hits,payload.kills,payload.total_xp,payload.level,
        card.id,count('CHOICE_APPLIED'),p.balance,p.revision,writes))
