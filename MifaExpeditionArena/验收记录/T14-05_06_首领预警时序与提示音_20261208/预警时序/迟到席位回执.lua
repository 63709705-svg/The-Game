local clock,received,probes,actions,after=0,0,0,0,0
local local_owner={get_id=function() return 1 end}
local late_owner={get_id=function() return 2 end}
local event,frame,complete
y3={
    player={with_local=function(fn) fn(local_owner) end},
    timer={loop=function(_,fn) frame=fn;return {remove=function() end} end},
    ctimer={wait=function() end},
    sync={
        onSync=function(_,fn) event=fn end,
        send=function(_,data)
            if data.request_seat then
                if data.request_seat==2 and clock>=241 then
                    event({run='room',seq=1,ok=true},late_owner)
                end
            elseif data.seq==1 then
                received=received+1
                if clock>=20 then event(data,local_owner) end
            elseif data.seq==2 then
                event(data,local_owner)
            end
        end
    }
}
local ctx={expected_players=2,run='room',record=function(kind,detail)
    if kind=='ART_TEST_END' then
        assert(detail:find('cases=2 failures=0 owners=2',1,true),detail)
        complete=true
    end
end}
require('mifa_native_scenario').start(ctx,'ART_TEST',100,function(_,_,_,owners)
    owners('camp_ready',function() probes=probes+1;return true end)
    owners('start',function() actions=actions+1;return true end)
end,true)
for i=1,400 do
    clock=i
    frame()
    if actions>0 and after==0 then
        local before=received
        event({run='room',seq=1,request_seat=1},late_owner)
        assert(received==before+1,'a late client could not get the cached receipt after the barrier')
        event({run='room',seq=2,ok=true},late_owner)
        after=i
    end
end
assert(complete and after>=241 and probes==1 and actions==1)
print('PASS delayed subscription beyond 240 frames; cached camp receipt remained available after start; action invoked once')
