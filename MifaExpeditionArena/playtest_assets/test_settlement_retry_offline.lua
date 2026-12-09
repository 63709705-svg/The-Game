-- Run the production round, account store and sync receivers with four isolated in-memory archives.
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Training=require 'mifa_training'
local View=require 'mifa_training_view'
local Build=require 'mifa_spell_build'

local players,heroes,online={}, {}, {true,true,true,true}
local cache,disk,head_writes={}, {}, {0,0,0,0}
local callbacks,acks={},{}
local local_owner,last_input
local fail_p3=true
local namespace='T'..('4'):rep(32)
local head=Account.key(namespace)
local function copy(slot)
    local result={}
    for k,v in pairs(slot) do result[k]=v end
    return result
end
for seat=1,4 do
    players[seat]={get_id=function() return seat end,
        upload_save_data=function() disk[seat]=copy(cache[seat]) end}
    heroes[seat]={build=Build.new()}
    cache[seat],disk[seat]={},{}
end
y3={save_data={},player={},sync={}}
function y3.save_data.load_table(player,slot,realtime)
    assert(realtime)
    if slot==1 then return {} end -- No legacy training receipt exists in these new archives.
    assert(slot==2)
    local seat=player:get_id()
    return setmetatable({},{
        __index=cache[seat],
        __newindex=function(_,key,value)
            if key==head then
                if seat==3 and fail_p3 then fail_p3=false;error('P3 first head write failed') end
                head_writes[seat]=head_writes[seat]+1
            end
            cache[seat][key]=value
        end,
    })
end
function y3.sync.onSync(channel,receive) callbacks[channel]=receive end
function y3.sync.send(channel,data)
    assert(channel=='mifa_training_save_ack' and local_owner)
    acks[#acks+1]={sender=local_owner,data=data}
end
-- Each owner emits only its own ACK. Hold the packets until the case delivers them.
function y3.player.with_local(fn)
    for seat=1,4 do
        if online[seat] then local_owner=players[seat];fn(local_owner) end
    end
    local_owner=nil
end
local function deliver(ack)
    callbacks.mifa_training_save_ack(ack.data,ack.sender)
end
local repeated_save_ack
local function record(event,details)
    if event=='ROUND_INPUT_SYNC' then last_input=details end
    if event=='TRAINING_SAVE' and details:find('code=already_present',1,true) then repeated_save_ack=details end
end

local round,training=0,nil
local function roster()
    local list={}
    for seat=1,4 do if online[seat] then list[#list+1]=seat end end
    return list
end
local function noop() end
local account=Session.new{
    roster=roster,online=function(id) return online[id] end,player=function(id) return players[id] end,
    hero=function(id) return heroes[id] end,stats=function(hero) return Build.stats(hero.build) end,
    phase=function() return training.phase() end,round=function() return round end,record=record,profile_key=namespace,
}
training=Training.new{
    run='settlement',round=function() return round end,tick=function() return 13 end,
    online=function(id) return online[id] end,record=record,account=account,
    paused=function() return false end,growth=function() return {level=2,xp=1,total=11} end,
    prepare=function()
        round=round+1
        -- Drop every player's transient slot view before the new camp loads its profiles.
        for id=1,4 do cache[id]=copy(disk[id]) end
    end,
    start=noop,clean=noop,
}
View.new{snapshot=training.state,submit=training.request,record=record}
local function action(id,name,want)
    local s=training.state(id)
    local token=table.concat({s.round,s.match_id,s.phase,s.save_status,s.attempt},'/')
    last_input=nil
    callbacks.mifa_training_action({action=name,round=s.round,attempt=s.attempt,token=token,origin='ui'},players[id])
    assert(last_input and last_input:find('accepted='..(want and '1' or '0'),1,true),last_input or name)
end

training.initialize()
training.control_step();training.control_step()
action(1,'start',true)
for seat=1,4 do
    for _=1,seat do training.enemy_died{last_source=seat} end
end
assert(training.finish('loss') and not training.finish('loss'))
local payload={}
for seat=1,4 do
    payload[seat]=training.state(seat).result
    local p=payload[seat]
    assert(p.player_id==seat and p.personal_kills==seat and p.kills==10 and p.reward==40 and not p.seal_success)
end
training.control_step();training.control_step()
assert(#acks==4 and not fail_p3)
for seat=1,4 do
    local a=acks[seat]
    assert(a.sender==players[seat] and a.data.match=='settlement.r1' and a.data.attempt==1)
    assert(a.data.status==(seat==3 and 'write_failed' or 'submitted'))
end
for _,seat in ipairs({4,3,1,2}) do deliver(acks[seat]) end
training.control_step()
assert(training.phase()=='result' and training.state(3).save_error=='write_failed')
for seat=1,4 do
    local s=account.snapshot(seat).profile
    assert(s.balance==(seat==3 and 0 or 40) and s.revision==(seat==3 and 0 or 1))
    assert((disk[seat][head]~=nil)==(seat~=3))
end
assert(table.concat(head_writes,',')=='1,1,0,1')
action(1,'return',false)

-- P1 already saved. P2 takes over immediately, but still waits for P3 to finish saving.
online[1]=false
assert(training.state(2).host==2 and not training.state(2).can_return)
action(2,'return',false)
action(4,'retry',false)
action(3,'retry',true);action(3,'retry',false)
training.control_step()
local retry=assert(acks[5])
assert(#acks==5 and retry.sender==players[3] and retry.data.attempt==2 and retry.data.status=='submitted')
deliver(acks[3]);deliver(acks[1])
assert(training.state(3).save_status=='saving' and training.state(3).attempt==2)
deliver(retry);deliver(retry)
training.control_step()
assert(training.phase()=='result' and training.state(2).can_return and not training.state(4).can_return)
for seat=1,4 do
    local ok,status=account.settle(seat,payload[seat])
    assert(ok and status=='already_present' and account.snapshot(seat).profile.balance==40)
end
action(1,'return',false);action(4,'return',false);action(2,'return',true)
training.control_step();training.control_step()
deliver(retry)
assert(round==2 and training.phase()=='prepare' and training.state(2).can_start and not account.snapshot(1))
for seat=1,4 do
    -- Read the saved head from all four archives, including the former host's unloaded profile.
    local ok,code,p=Account.open(players[seat],nil,namespace).load()
    assert(ok and code=='loaded' and p.balance==40 and p.revision==1 and p.last.match_id=='settlement.r1')
    if seat~=1 then
        local reloaded=account.snapshot(seat)
        assert(reloaded.status=='ready' and reloaded.profile.balance==p.balance and reloaded.profile.revision==p.revision)
    end
end
assert(table.concat(head_writes,',')=='1,1,1,1')
print('PASS four-seat loss, P3 head write failed: balances=40/40/0/40, other seats each committed once')
print('PASS P2 took over after saved P1 left; return blocked until P3 retry, ACK attempts=1/1/2/1')
print('PASS delayed and duplicate ACKs and settlement replay, camp reload: balances=40/40/40/40 revisions=1/1/1/1')

-- P2, P3 and P4 start a new expedition. Delivered messages use their owner's
-- original sender and immutable payload; the harness only controls delivery time.
local function finish_next_match()
    local offset=#acks
    action(2,'start',true)
    assert(training.finish('loss'))
    training.control_step();training.control_step()
    assert(#acks==offset+3)
    return acks[offset+1],acks[offset+2],acks[offset+3]
end
local function finish_timeout()
    for _=1,15*Build.hz+1 do training.control_step() end
    assert(training.phase()=='result')
end
local function copy_ack(ack,changes,sender)
    local data=copy(ack.data)
    for k,v in pairs(changes) do data[k]=v end
    return {sender=sender or ack.sender,data=data}
end
fail_p3=true
local confirmed,failed,held=finish_next_match()
deliver(confirmed);deliver(failed)
finish_timeout()
assert(training.state(3).save_error=='write_failed' and training.state(4).save_error=='timeout')
action(2,'return',false)
deliver(copy_ack(held,{match='settlement.r1'}))
deliver(copy_ack(held,{attempt=2}))
deliver(copy_ack(held,{},players[2]))
deliver(copy_ack(held,{status='read_failed'}))
deliver(copy_ack(failed,{status='submitted'}))
assert(training.state(3).save_error=='write_failed' and training.state(4).save_error=='timeout')
assert(training.state(4).can_retry and not training.state(2).can_return)
local taken=table.concat(head_writes,',')
deliver(held);deliver(held);deliver(copy_ack(held,{status='upload_failed'}))
assert(training.state(4).save_status=='saved' and not training.state(4).can_retry)
assert(table.concat(head_writes,',')==taken and account.snapshot(4).profile.balance==80)
action(2,'return',false) -- P3's actual write failure is still outstanding.
action(3,'retry',true);training.control_step();deliver(acks[#acks]);training.control_step()
action(2,'return',true);training.control_step();training.control_step()
print('PASS result-page acknowledgement: late owner success cleared only its timeout, wrong sender/match/attempt, failure, duplicate and success after a real write failure left other receipts intact.')

local p2,p3,p4=finish_next_match()
deliver(p2);finish_timeout()
action(4,'retry',true)
deliver(p4)
assert(training.state(4).save_status=='pending')
-- While P4 retries, the P3 owner confirms the original successful write.
deliver(p3)
assert(training.phase()=='saving' and training.state(3).save_status=='saved')
training.control_step()
local retried=acks[#acks]
assert(retried.sender==players[4] and retried.data.attempt==2 and retried.data.status=='already_present')
deliver(p4)
assert(training.state(4).save_status=='saving')
finish_timeout()
deliver(p4)
assert(training.state(4).save_error=='timeout' and not training.state(2).can_return)
local before_confirm=table.concat(head_writes,',')
deliver(retried);deliver(retried);deliver(copy_ack(retried,{status='write_failed'}))
assert(repeated_save_ack and repeated_save_ack:find('parent_message_id=save.p4.a2 ',1,true)
    and repeated_save_ack:find('stored_credit_id=credit.p4',1,true),'existing credit ACK must reference this save attempt')
assert(training.state(2).can_return and training.state(4).save_status=='saved')
assert(table.concat(head_writes,',')==before_confirm)
action(2,'return',true);training.control_step();training.control_step()
for id=2,4 do
    local p=account.snapshot(id).profile
    assert(p.balance==120 and p.revision==3 and p.last.match_id=='settlement.r3')
end
print('PASS manual retry superseded attempt 1 immediately; P3 late success during saving and P4 late already_present after the second timeout allowed return without another credit. Three reopened profiles held 120 coins at revision 3.')
