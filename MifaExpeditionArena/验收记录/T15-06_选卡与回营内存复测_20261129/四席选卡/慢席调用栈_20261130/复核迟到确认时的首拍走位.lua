-- Replay the four acknowledgements at different ticks with the real scenario driver.
package.path='MifaExpeditionArena/maps/EntryMap/script/?.lua;'..package.path
package.loaded.mifa_native_scenario=assert(loadfile('MifaExpeditionArena/maps/EntryMap/script/mifa_native_scenario.lua'))()
local check=assert(loadfile('MifaExpeditionArena/maps/EntryMap/script/mifa_natural_party_check.lua'))()
local function trial(delay,aligned)
    local phase,tick='prepare',0
    local drive,sync_receive,held,survey_started
    local moves={}
    local function account() return {status='ready',profile={balance=0,rank=0}} end
    local ctx={expected_players=4,run='calibration',account={snapshot=account},tick=function()return tick end,
        roster=function()return {1,2,3,4} end,round_view={inspect=function()return {visible=true}end},
        training={phase=function()return phase end,state=function()return {can_start=true}end},record=function()end}
    function ctx.round_view.test_native_click(action)
        assert(action=='start')
        phase='battle'
        return true
    end
    local function owner(id)return {get_id=function()return id end}end
    local function deliver(data)for id=1,4 do sync_receive(data,owner(id)) end end
    arg={lua_mifa_choice_stacks=aligned and 'yes' or nil,lua_mifa_independent_movement='yes'}
    python={debug_ns_timestamp=function()return 0 end}
    y3={sync={onSync=function(_,f)sync_receive=f end,
        send=function(_,d)if d.seq==1 or tick>=delay then deliver(d) else held=d end end},
        player={with_local=function(f)f(owner(1))end},ctimer={wait=function()end},
        timer={loop=function(_,f)drive=f; return {remove=function()end}end}}
    package.loaded.mifa_party_movement_check={new=function()
        return function(t)moves[#moves+1]=t end
    end}
    package.loaded.mifa_expedition_check={survey=function(_,_,_,_,pilot)
        survey_started=tick
        while true do
            if tick%6==1 then pilot.steer_party(tick) end
            coroutine.yield()
        end
    end}
    check.start(ctx)
    for _=1,200 do
        if phase=='battle' then tick=tick+1 end
        if held and tick>=delay then deliver(held);held=nil end
        drive()
        if tick>=13 then break end
    end
    assert(survey_started~=nil,'survey did not start')
    local result=table.concat(moves,',')
    return result,survey_started
end
for _,latency in ipairs({0,1,2,7,8}) do
    local result,start=trial(latency,true)
    assert(result=='1,7,13',result)
    print('aligned',latency,start,result)
end
local ordinary,start=trial(2,false)
assert(ordinary=='7,13',ordinary)
print('original',2,start,ordinary)
