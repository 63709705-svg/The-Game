-- Reproduce a transport that keeps a disconnected player in the engine roster.
local Training=require 'mifa_training'
local hz=require('mifa_spell_build').hz

local function room()
    local t={online={true,true},present={true,true},acks={},credited={},settled={},handlers={}}
    local round=0
    local ids={{get_id=function() return 1 end},{get_id=function() return 2 end}}
    local owner
    y3={sync={},player={}}
    function y3.sync.onSync(channel,handler) t.handlers[channel]=handler end
    function y3.sync.send(channel,data)
        if channel=='mifa_training_save_ack' then t.acks[owner:get_id()]=data
        elseif channel=='mifa_settlement_presence' and t.delayed then
            t.delayed[#t.delayed+1]={data,owner}
        else t.handlers[channel](data,owner) end
    end
    function y3.player.with_local(fn)
        for id=1,2 do if t.present[id] then owner=ids[id];fn(owner) end end
        owner=nil
    end
    local function noop() end
    local account={ready=function() return true end,prepare=noop,depart=noop,step=noop,attach=noop,
        reserve_match=function() return not t.fail_reserve,'write_failed' end,
        seal_match=function(_,results) t.sealed=results;return not t.fail_seal,'upload_failed',{true,true} end,
        ack_match=function(_,id) t.credited[id]=true end,
        settle=function(id,result)
            if t.settled[id]==result.match_id then return true,'already_present' end
            t.settled[id]=result.match_id
            return true,'submitted'
        end}
    local tr=Training.new{account=account,run='probe',round=function()return round end,tick=function()return 12 end,
        paused=function()return false end,record=noop,online=function(id)return t.online[id] end,
        prepare=function()round=round+1 end,clean=noop,start=noop,
        growth=function()return {level=1,xp=0,total=0} end,settlement_handoff=true,
        disconnected=function(id)return t.lost==id end,retire_unresponsive=function(id)t.online[id]=false end}
    tr.initialize()
    function t.start() return tr.request(1,round,'start') end
    function t.step(n) for _=1,n do tr.control_step() end end
    function t.deliver(id) t.handlers.mifa_training_save_ack(assert(t.acks[id]),ids[id]) end
    t.training=tr
    return t
end

for _,missing in ipairs({1,2}) do
    local t=room()
    local survivor=3-missing
    assert(t.start())
    t.present[missing]=false
    assert(t.training.finish('loss'));t.step(2);t.deliver(survivor)
    assert(t.sealed[missing] and not t.credited[missing])
    t.step(15*hz+2)
    assert(t.online[missing] and not t.training.state(survivor).can_return)
    t.step(15*hz+2)
    assert(not t.online[missing] and t.training.state(survivor).can_return)
    assert(t.training.request(survivor,1,'return') and t.training.state(survivor).can_start)
end

local t=room()
t.fail_reserve=true
t.start()
assert(t.training.phase()=='prepare' and t.training.state(1).reserve_error)
t.fail_reserve=false
assert(t.start())
t.fail_seal=true
assert(t.training.finish('loss'));t.step(2);t.deliver(1)
t.step(35*hz)
assert(t.training.state(1).seal_error and not t.training.state(1).can_return)
t.fail_seal=false;t.step(45*hz)
assert(t.online[2] and t.training.state(2).can_retry and not t.training.state(1).can_return)
t.deliver(2)
assert(t.credited[2] and t.training.state(1).can_return)

local delayed=room()
delayed.delayed={}
assert(delayed.start() and delayed.training.finish('loss'))
delayed.step(2);delayed.deliver(1);delayed.step(15*hz+2)
for _=1,4 do
    delayed.step(7*hz)
    local first=delayed.delayed[1]
    assert(first and #delayed.delayed>=2 and delayed.online[2])
    delayed.handlers.mifa_settlement_presence(first[1],first[2])
    delayed.delayed={}
end
assert(delayed.online[2] and delayed.training.state(2).can_retry)
delayed.deliver(2)
assert(delayed.training.state(1).can_return)

local retrying=room()
assert(retrying.start() and retrying.training.finish('loss'))
retrying.step(2);retrying.deliver(1)
local first_ack=assert(retrying.acks[2])
retrying.step(35*hz)
assert(retrying.online[2] and retrying.training.state(2).can_retry)
assert(retrying.training.request(2,1,'retry',1))
retrying.step(1)
assert(retrying.acks[2].attempt==2 and retrying.acks[2].status=='already_present')
retrying.handlers.mifa_training_save_ack(first_ack,{get_id=function() return 2 end})
assert(retrying.training.state(2).save_status=='saving' and not retrying.training.state(1).can_return)
retrying.deliver(2);retrying.step(1)
assert(retrying.training.request(1,1,'return') and retrying.online[1] and retrying.online[2])
print('Connected P2 retried after both timeouts; the first ACK did not open camp, the second admitted both seats.')

for _,disconnected in ipairs({true,false}) do
    local r=room()
    assert(r.start())
    r.online[2],r.present[2]=false,false
    if disconnected then r.lost=2 end
    assert(r.training.finish('loss'));r.step(2);r.deliver(1);r.step(2)
    assert((r.sealed[2]~=nil)==disconnected and not r.credited[2] and r.training.state(1).can_return)
end
print('Transport loss of either seat, connected late ACK, write retry, confirmed disconnect and voluntary leave passed.')
