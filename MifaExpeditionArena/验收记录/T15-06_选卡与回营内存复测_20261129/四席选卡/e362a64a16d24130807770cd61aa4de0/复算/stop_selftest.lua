local n,marks=0,{}
python={debug_ns_timestamp=function() n=n+100;return n end}
local state=assert(loadfile('mifa_choice_stop_study.lua'))().new(function(k,v) marks[#marks+1]=k..' '..v end)
local owner={get_id=function()return 1 end}
local function voice()
    local snd={stops=0,volumes={}}
    function snd:stop(o,imm) assert(o==owner and imm);self.stops=self.stops+1 end
    function snd:set_volume(o,v) assert(o==owner and v==0); self.volumes[#self.volumes+1]=v end
    return {kind='hit',bus='ordinary',expires=30,token='real-token',sound=snd}
end
for sequence=1,8 do
    local v,w=voice(),voice()
    state.open(owner,2);state.retire(owner,v,20);state.retire(owner,w,20)
    local immediate=(sequence-1)%4<2
    for _,value in ipairs({v,w}) do assert(value.sound.stops==(immediate and 1 or 0));assert(#value.sound.volumes==(immediate and 0 or 1)) end
    n=n+300000000;state.step(owner);assert(w.sound.stops==(immediate and 1 or 0))
    n=n+51000000;state.step(owner)
    for _,value in ipairs({v,w}) do assert(value.sound.stops==1) end
    state.close(owner)
end
print('Eight interleaved pauses retired 16 native-voice stand-ins; every queued stop executed once after 350 ms.')
