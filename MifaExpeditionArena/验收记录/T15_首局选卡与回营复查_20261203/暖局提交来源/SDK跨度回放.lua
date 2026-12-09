local trace=dofile('mifa_warm_sdk_spans.lua')
local original=function(x) return x,nil,'third',nil end
local feedback={play_native=original}
y3={ui={create_ui=original,remove=original,set_text=original},sound={stop=original},
    unit={create_unit=original,reborn=original,remove=original,replace_model=original}}
require=function(name) assert(name=='mifa_feedback');return feedback end
local now,registered,calls,batches,ended=0,0,0,0,false
local function clock() now=now+1;return now end
local function record(event,detail)
    if event=='PARTY_WARM_CALLS_BEGIN' then
        registered=tonumber(detail:match('methods=(%d+)'))
    elseif event=='PARTY_WARM_CALLS' then
        batches=batches+1
        for name,a,b in detail:gmatch('([a-z_]+),(%d+),(%d+)') do
            assert(name=='ui_text' and tonumber(a)<tonumber(b))
            calls=calls+1
        end
    elseif event=='PARTY_WARM_CALLS_END' then
        assert(detail:match('batches=3 calls=137$'));ended=true
    end
end
local stop=trace.start(record,clock)
for i=1,137 do
    local values=table.pack(y3.ui.set_text(i))
    assert(values.n==4 and values[1]==i and values[2]==nil and values[3]=='third' and values[4]==nil)
end
stop()
for _,object in ipairs({y3.ui,y3.sound,y3.unit,feedback}) do
    for _,method in pairs(object) do assert(method==original) end
end
assert(registered==9 and calls==137 and batches==3 and ended)
print('Preserved four return slots and restored all nine SDK methods; 137 intervals in three batches.')
