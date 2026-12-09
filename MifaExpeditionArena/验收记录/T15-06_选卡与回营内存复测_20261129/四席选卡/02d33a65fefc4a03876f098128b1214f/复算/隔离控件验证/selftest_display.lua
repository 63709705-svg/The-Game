-- Runs only in an independent Lua 5.4 state with synthetic clocks and native checks.
local elapsed=1000000000
python={debug_ns_timestamp=function() return elapsed end}
local events,cue_calls,hides={},0,0
local study=assert(loadfile('mifa_choice_display_study.lua'))().new(function(marker,detail)
    assert(marker=='NATURAL_CHOICE_DISPLAY')
    events[#events+1]=detail
end)
local feedback={cue=function(kind,point,seat,token)
    assert(kind=='choice_open' and point==nil and seat==1 and token:match('^1/test/'))
    cue_calls=cue_calls+1
end}
local visible=false
local w={is_visible=function() return visible end}
local panel={buttons={{button=w},{button=w},{button=w}},nodes={{w=w}}}
local panels={level=panel}
local function hide() hides=hides+1; visible=false end
-- Rewards 1 and 2 are consecutive in the same freeze. Later rewards open fresh pauses.
local plan={true,false,false,true}
for seq=1,4 do
    if seq>2 then study.pause_closed() end
    local token='1/test/'..seq
    local due=elapsed + (plan[seq] and 350000000 or 0)
    local click=elapsed+1400000000
    assert(study.open(1,token,feedback,hide,panels)==(not plan[seq]))
    assert(not study.input_ready(token))
    if elapsed<due then
        elapsed=due-1
        assert(not study.open(1,token,feedback,hide,panels))
        elapsed=due
        assert(study.open(1,token,feedback,hide,panels))
    end
    visible=true
    study.visible(token,panel)
    study.visible(token,nil)
    elapsed=click-1
    assert(not study.input_ready(token))
    elapsed=click
    assert(study.input_ready(token))
    study.request(token)
    elapsed=elapsed+1000000000
end
assert(events[1]:find('pause_sequence=1 reward_in_pause=1',1,true))
assert(events[6]:find('pause_sequence=1 reward_in_pause=2',1,true))
assert(events[11]:find('pause_sequence=2 reward_in_pause=1',1,true))
assert(events[16]:find('pause_sequence=3 reward_in_pause=1',1,true))
assert(cue_calls==4 and hides==4 and #events==20)
for i=1,4 do
    for j,stage in ipairs({'intent','cue_return','hidden','visible','request'}) do
        assert(events[(i-1)*5+j]:find('stage='..stage..' ',1,true))
    end
end