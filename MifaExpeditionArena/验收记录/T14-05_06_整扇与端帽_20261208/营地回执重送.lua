local driver=require 'mifa_native_scenario'
local owner={get_id=function() return 1 end}
local peer={get_id=function() return 2 end}
local callback,step
local camp_send,camp_probe,action_probe,finishes=0,0,0,0
y3={
    sync={
        onSync=function(_,fn) callback=fn end,
        send=function(_,payload)
            if payload.seq==1 then
                camp_send=camp_send+1
                if camp_send==1 then return end
            end
            callback(payload,owner)
            callback(payload,peer)
        end,
    },
    player={with_local=function(fn) fn(owner) end},
    timer={loop=function(_,fn) step=fn;return {remove=function() end} end},
    ctimer={wait=function() end},
}
local ctx={run='test',expected_players=2,record=function(kind,detail)
    if kind=='ART_TEST_END' then
        assert(detail:find('cases=2 failures=0 owners=2',1,true),detail)
        finishes=finishes+1
    end
end}
driver.start(ctx,'ART_TEST',30,function(_,_,_,owners)
    owners('camp_ready',function() camp_probe=camp_probe+1;return true end)
    owners('start',function() action_probe=action_probe+1;return true end)
end,true)
for _=1,20 do step() end
assert(finishes==1 and camp_send==2 and camp_probe==1 and action_probe==1)
print('PASS camp first receipt dropped; resent cached receipt; start action invoked once')
