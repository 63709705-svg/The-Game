from pathlib import Path
import ast
import runpy
HERE=Path(__file__).resolve().parent
run=runpy.run_path(str(HERE.parent/'早期Tracy诊断/test_early.py'))['run']
for p in HERE.glob('*.py'):ast.parse(p.read_text('utf8'))
for p in HERE.glob('*.lua'):run("assert(load([=====["+p.read_text('utf8')+"]=====]))")
module=(HERE/'mifa_target_tracy_check.lua').read_text('utf8')
run("""local mod=assert(load([=====["""+module+"""]=====]))()
for _,target in ipairs({3,5,7}) do
    local q,cb,net,enabled,quit=100000000000,nil,nil,false,false
    local rid=string.rep('a',32)
    local markers={armed=true}
    local phase='prepare'
    local s={level=1,xp=0,required=38}
    local records={}
    local player={get_id=function()return 3 end,exit_game=function()quit=true end}
    arg={lua_mifa_target_tracy_seat='3',lua_mifa_target_tracy=tostring(target)}
    python={debug_ns_timestamp=function()q=q+100;return q end}
    enable_lua_profile=function(v)enabled=v end
    script_path='test/?'
    io.open=function(path,mode)
        local name=assert(path:match('target_tracy_(%a+).txt$'))
        local raw='run='..rid..' stage='..name..' seat=3\\n'
        if mode=='rb' and markers[name] then return {read=function()return raw end,close=function()end} end
        if mode=='wb' then return {write=function(_,v)assert(v==raw);markers[name]=true end,close=function()end} end
        assert(mode=='rb')
    end
    y3={ctimer={loop=function(_,f)cb=f end,wait=function()error('P3 must leave in the current callback')end},
        player={with_local=function(f)f(player)end},sync={onSync=function(_,f)net=f end,send=function(_,v)net(v,player)end}}
    local d=mod.new({run=rid,training={phase=function()return phase end},growth={state=function()return s end,paused=function()return false end},
        record=function(k,v) records[#records+1]=k..' '..v end})
    local function step()q=q+50000000;cb()end
    d.prepare(step)
    phase='battle';s.level=target-1;step();assert(enabled)
    s.xp=target==5 and 18 or 30;d.event('XP_TEAM','');assert(not markers.trigger)
    s.xp=target==5 and 22 or 34;d.event('XP_TEAM','');assert(markers.trigger)
    markers.connected=true;step()
    d.event('CHOICE_OPEN','batch=r1.level'..target..' level='..target)
    assert(not d.finished());d.event('PACE_CHOICE','')
    d.event('CHOICE_CLOSE','batch=r1.level'..target..' level='..target)
    assert(d.finished());d.mark_return()
    for i=1,20 do step() end
    assert(enabled and not quit);markers.complete=true;step();assert(not enabled and quit)
    assert(table.concat(records,' '):find(target==5 and 'source=XP_TEAM xp=22 required=38 remaining=16' or 'source=XP_TEAM xp=34 required=38 remaining=4',1,true))
end""")
run("""local mod=assert(load([=====["""+module+"""]=====]))()
for _,seat in ipairs({1,2,4}) do
    local rid,cb,net,quit,release=string.rep('b',32),nil,nil,false,false
    arg={lua_mifa_target_tracy_seat='3',lua_mifa_target_tracy='5'};script_path='test/?'
    python={debug_ns_timestamp=function()return 10000000 end}
    local p={get_id=function()return seat end,exit_game=function()quit=true end}
    io.open=function(path,mode)
        assert(mode=='rb');if not release then return nil end
        assert(path:find('target_tracy_released.txt',1,true))
        return {read=function()return 'run='..rid..' stage=released seat=3\\n'end,close=function()end}
    end
    y3={ctimer={loop=function(_,f)cb=f end,wait=function(_,f)f()end},player={with_local=function(f)f(p)end},
        sync={onSync=function(_,f)net=f end,send=function()error('peer should not send target signals')end}}
    enable_lua_profile=function()error('peer should not profile')end
    local end_count=0
    local d=mod.new({run=rid,training={phase=function()return 'battle' end},growth={paused=function()return false end},
        record=function(k)assert(k=='TARGET_TRACY_SAVED_END');end_count=end_count+1 end})
    net({run=rid,stage='armed'},{get_id=function()return 3 end})
    d.prepare(function()error('peer not armed')end)
    d.event('CHOICE_CLOSE','batch=r1.level5 level=5');assert(d.finished());d.mark_return()
    cb();assert(not quit);release=true;cb();assert(quit and end_count==1);cb();assert(end_count==1)
end""")
print('Short target: 3/5/7 real-XP gate; independent local and logic anchors; return before close; all sidecar stages passed.')
