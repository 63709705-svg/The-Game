-- Exercise the production guide, local HUD and account through independent seat fixtures.
local Guide=require 'mifa_first_move'
local Session=require 'mifa_account_session'
local Account=require 'mifa_account'
local View=require 'mifa_growth_view'
local players,units,cache,disk,views={},{},{},{},{}
local flags,saved_flags={},{}
local round,tick,viewer,phase,locked=1,0,1,'prepare',false
local mouse,receive,upload_failure,read_failure
local log,completed={},{}
local ns='T'..('4'):rep(32)..'MOVE'
local function point(x,y)
    return {get_x=function() return x end,get_y=function() return y end}
end
local function copy(t)
    local result={}
    for k,v in pairs(t) do result[k]=v end
    return result
end
local function widget()
    local w={visible=true,handle={}}
    for _,method in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color','set_text',
        'set_widget_relative_scale','set_absolute_pos','remove'}) do w[method]=function() end end
    function w:set_visible(value) self.visible=value end
    function w:is_visible() return self.visible end
    function w:create_child() return widget() end
    return w
end
arg={}
GameAPI={set_ui_comp_swallow=function(_,_,swallow) assert(swallow==false) end,get_ui_resolution_y=function() return 720 end}
y3={game={event=function(_,name,key,cb) assert(name=='本地-鼠标-按下' and key=='RIGHT');mouse=cb end},
    sync={onSync=function(_,cb) receive=cb end,send=function(_,msg) receive(msg,players[viewer]) end},
    player={with_local=function(fn) fn(players[viewer]) end},
    ui={get_ui=widget,get_window_width=function() return 1280 end,get_window_height=function() return 720 end},
    save_data={load_table=function(p,slot,realtime)
        assert(slot==3 and realtime)
        if read_failure==p:get_id() then read_failure=nil;error('interrupted guide read') end
        return flags[p:get_id()]
    end}}
local backend={read=function(p,key) return cache[p:get_id()][key] end,
    write=function(p,key,value) cache[p:get_id()][key]=value end,
    upload=function(p)
        local id=p:get_id()
        if upload_failure==id then upload_failure=nil;error('interrupted upload') end
        disk[id]=copy(cache[id])
    end}
for id=1,4 do
    players[id]={get_id=function() return id end,upload_save_data=function()
        if upload_failure==id then upload_failure=nil;error('interrupted guide upload') end
        saved_flags[id]=copy(flags[id])
    end}
    cache[id],disk[id],flags[id],saved_flags[id]={},{},{},{}
    local u={p=point(0,0),moving=false}
    function u:get_point() return self.p end
    function u:get_attr(name) assert(name=='移动速度');return 300 end
    function u:is_moving() return self.moving end
    function u:event(name,callback)
        assert(name=='单位-接收命令' and not self.callback)
        self.callback=callback
        return {remove=function() self.callback=nil end}
    end
    units[id]=u
end
assert(Account.seed_legacy(players[2],ns,{balance=300,rank=1,hunt_unlocked=true,paid={}},backend))
local old=Account.open(players[2],backend,ns)
assert(old.buy('old.pull',0,'prepare','RS_002'))
assert(not cache[2][old.key]:find('first_move_done',1,true))
local session=Session.new{player=function(id) return players[id] end,roster=function() return {1,2,3,4} end,
    online=function() return true end,phase=function() return phase end,profile_key=ns,backend=backend,first_move_guide=true,
    record=function(kind,msg) log[#log+1]=kind..' '..msg end}
local function load_profiles() session.prepare();session.step();session.step();assert(session.ready()) end
load_profiles()
local function active(id) return phase=='battle' and not locked and session.needs_first_move(id) end
local function refresh()
    local original=viewer
    for id=1,4 do viewer=id;views[id].refresh_move_guide() end
    viewer=original
end
local guide=Guide.new{active=active,done=session.first_move_done,tick=function() return tick end,round=function() return round end,
    complete=function(id,kind)
        assert(session.complete_first_move(id) and not completed[id]);completed[id]=kind
        refresh();return true
    end}
local state={round=round,level=1,xp=0,threshold=10}
for i=1,500 do cache[1]['old'..i]=true end
setmetatable(cache[1],{__newindex=function() error('economic slot full') end})
for id=1,4 do
    viewer=id;views[id]=View.new{needs_move_guide=active};views[id].update(state)
    assert(not views[id].inspect().move_guide_visible and not session.complete_first_move(id))
end
phase='battle'
for id=1,4 do guide.watch(id,units[id]) end
refresh()
local function visible(id) return views[id].inspect().move_guide_visible end
local function click(id,x,y,over_ui)
    viewer=id;mouse(nil,{player=players[id],pointing_world_pos=point(x,y),is_click_swallowed_by_ui=over_ui})
end
local function order(id,x,y,kind)
    units[id].callback(nil,{cmd_type=kind or 1,point=point(x,y)})
end
local function move(id,x,y,moving)
    units[id].p,units[id].moving=point(x,y),moving
    tick=tick+1;guide.step()
end
for id=1,4 do assert(visible(id) and not session.snapshot(id).profile.first_move_done) end
order(1,240,0);move(1,8,0,true) -- scenario/program orders alone
click(1,240,0,true);order(1,240,0);move(1,16,0,true)
click(1,310,0);order(1,350,0);move(1,24,0,true)
guide.clear(1)
guide.keyboard(1,units[1]);order(1,300,0);move(1,24,0,false) -- blocked against wall
order(1,0,0,0);move(1,28,0,true) -- stale intent after a stop
guide.keyboard(1,units[1]);order(1,350,0);move(1,900,0,true) -- teleport
assert(visible(1) and not completed[1])
locked=true
for id=1,4 do viewer=id;guide.clear(id);views[id].set_paused(true);assert(not visible(id)) end
click(1,420,0);order(1,420,0);guide.keyboard(1,units[1]);move(1,910,0,true)
locked=false
for id=1,4 do viewer=id;views[id].set_paused(false);assert(visible(id)) end
guide.keyboard(1,units[2]);move(1,920,0,true);assert(visible(1)) -- other body
guide.keyboard(1,units[1]);order(1,1200,0);move(1,929,0,true)
assert(completed[1]=='keyboard' and not visible(1) and visible(2) and visible(3) and visible(4))
assert(session.snapshot(1).profile.first_move_done and session.snapshot(1).profile.revision==0)
print('PASS local HUD, selection pause, program movement, swallowed/mismatched click, wall, stop, teleport and own WASD displacement')

-- Ground clicks can reach the synchronized handler either side of the native order.
click(2,24,12);order(2,24,12);move(2,10,5,true)
assert(completed[2]=='mouse' and not visible(2) and visible(3))
local p=session.snapshot(2).profile
assert(p.first_move_done and p.balance==200 and p.pull_rank==1 and p.rank==1 and p.hunt_unlocked and p.revision==1)
local ok,code,again=old.buy('old.pull',0,'prepare','RS_002')
assert(ok and code=='already_present' and again.revision==1 and saved_flags[2]['Move1'..ns]==true)
order(3,12,0);move(3,12,0,false);assert(visible(3))
upload_failure=3;click(3,12,0);tick=tick+1;guide.step()
assert(completed[3]=='mouse' and not visible(3) and visible(4))
assert(not session.snapshot(3).profile.first_move_done and next(saved_flags[3])==nil)
phase='prepare';load_profiles() -- A locally written flag is still awaiting upload.
assert(not session.snapshot(3).profile.first_move_done and not session.needs_first_move(3))
for _=1,101 do session.retry_first_moves() end
assert(session.snapshot(3).profile.first_move_done and saved_flags[3]['Move1'..ns]==true)
assert(table.concat(log,'\n'):find('seat=3 action=first_move status=upload_failed',1,true))
assert(table.concat(log,'\n'):find('seat=3 action=first_move status=already_present',1,true))
phase='battle'
print('PASS clicks in both arrival orders, short path, old economic receipt, pending save across camp return and idempotent retry')

click(4,44,0);order(4,44,0);guide.reset()
assert(not units[4].callback)
for id=1,4 do viewer=id;views[id].reset(nil);cache[id],flags[id]=copy(disk[id]),copy(saved_flags[id]);assert(not visible(id)) end
round=2;phase='prepare';read_failure=4;load_profiles()
state.round=2;phase='battle'
for id=1,4 do
    viewer=id;views[id].update(state)
    assert(not visible(id) and not session.needs_first_move(id))
end
guide.watch(4,units[4]);move(4,12,0,true);assert(not visible(4))
for _=1,101 do session.retry_first_moves() end
refresh();assert(visible(4) and session.needs_first_move(4))
click(4,18,0);order(4,18,0);move(4,18,0,false);assert(completed[4]=='mouse')
local other=Session.new{player=function() return players[2] end,roster=function() return {2} end,
    online=function() return true end,phase=function() return 'battle' end,first_move_guide=true,backend=backend,record=function() end}
other.prepare();other.step();other.step()
assert(other.needs_first_move(2) and other.snapshot(2).profile.balance==0 and flags[2].Move1==nil)
assert(other.complete_first_move(2) and flags[2].Move1==true and saved_flags[2]['Move1'..ns]==true)
print('PASS cold second expedition, late guide-read recovery during combat, full 500-key economic slot, separate real/test progress keys')
