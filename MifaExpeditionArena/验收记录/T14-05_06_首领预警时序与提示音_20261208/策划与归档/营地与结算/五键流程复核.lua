-- Production role gate, round state machine and UI; substitute the SDK widgets, transport and storage.
local Training,Roles,View=require 'mifa_training',require 'mifa_roles',require 'mifa_training_view'
local function noop() end
local Widget={}
function Widget:create_child(kind)
    local w=setmetatable({kind=kind,visible=true,parent=self,owner=self.owner},{__index=Widget})
    table.insert(self.owner,w)
    return w
end
function Widget:add_local_event(_,cb) self.click=cb end
function Widget:set_button_enable(b) self.enabled=b end
function Widget:set_visible(b) self.visible=b end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
function Widget:set_text(t) self.text=t end
function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function Widget:get_absolute_x() return self.x or 0 end
function Widget:get_absolute_y() return self.y or 0 end
for _,name in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_show_room_background_color','set_widget_relative_scale','set_image'}) do Widget[name]=noop end
local function visible(w)
    while w do if w.visible==false then return false end;w=w.parent end
    return true
end
local samples=0
local function round_test(expedition,win)
    local active,serial,tick,defeated=1,0,0,false
    local clients={};local bus,role_bus,acks={},{[1]={},[2]={}},{}
    local players={}
    for i=1,2 do players[i]={handle=i,get_id=function() return i end} end
    for i=1,2 do
        local items={}
        clients[i]={items=items,hud=setmetatable({owner=items},{__index=Widget}),
            chrome=setmetatable({owner=items},{__index=Widget})}
    end
    y3={ui={get_ui=function(p,path)return path=='GameHUD' and clients[p:get_id()].hud or clients[p:get_id()].chrome end,
        get_window_width=function()return 1280 end,get_window_height=function()return 720 end},
        player={with_local=function(fn) fn(players[active]) end},
        sync={onSync=function(name,cb)
            if name:find('mifa_camp_role',1,true) then role_bus[active][name]=cb else bus[name]=cb end
        end,send=function(name,data)
            if name=='mifa_camp_role_ready' then acks[#acks+1]={name,data,players[active]}
            elseif name=='mifa_camp_role' then
                for peer=1,2 do role_bus[peer][name](data,players[active]) end
            else bus[name](data,players[active]) end
        end}}
    GameAPI={get_ui_resolution_y=function() return 1080 end}
    local function online(i) return i<=2 end
    local training
    local roles={}
    for seat=1,2 do
        active=seat
        roles[seat]=Roles.new{round=function() return serial end,phase=function() return training.phase() end,
            online=online,apply=noop,record=noop}
    end
    local account={ready=function() return true end,prepare=noop,depart=noop,step=noop,
        attach=function(p) p.account_base=win and 100 or 40;p.account_bonus=0;p.account_total=p.account_base end,
        settle=function()return true,'submitted' end}
    local Account=require 'mifa_account'
    local backend=require('mifa_natural_party_check').room_accounts()
    local profiles={}
    for id,amount in ipairs({59,241}) do
        local name='T'..('a'):rep(32)..'C14'
        assert(Account.seed_legacy(players[id],name,{balance=amount,rank=0,hunt_unlocked=false,paid={}},backend))
        local ok,_,p=Account.open(players[id],backend,name).load()
        assert(ok and p.balance==amount)
        profiles[id]={status='ready',profile=p}
    end
    local ex=expedition and {limit=9600,state=function() return {stage=1} end}
    training=Training.new{run='flowcopy',round=function() return serial end,tick=function() return tick end,
        online=online,paused=function()return false end,growth=function()return {level=2,xp=1,total=11}end,
        prepare=function() serial=serial+1 end,start=noop,clean=noop,lock_scene=noop,end_field=noop,enter_boss=noop,
        boss_defeated=function()return defeated end,roles=expedition and roles[1] or nil,expedition=ex,account=account,record=noop}
    training.initialize()
    local views={}
    local function fresh(seat)
        active=seat
        views[seat]=View.new{snapshot=training.state,roles=expedition and roles[seat] or nil,
            meta_snapshot=expedition and function(id) return profiles[id] end or nil,record=noop,submit=training.request}
    end
    for s=1,2 do fresh(s) end
    local function snap(seat,tag,expected,can_start)
        active=seat
        views[seat].step()
        local found={}
        local active_start=false
        for _,w in ipairs(clients[seat].items) do
            if visible(w) and w.text then
                for _,key in ipairs({'开始远征','准备出发','等待队友准备','此地灯路已恢复','本次远征结束'}) do
                    if w.text:sub(1,#key)==key then
                        assert(not found[key],tag..' leaked copy: '..key)
                        found[key]=w.text
                    end
                end
                if w.text=='开始远征' then active_start=w.parent.enabled end
            end
        end
        for _,key in ipairs({'开始远征','准备出发','等待队友准备','此地灯路已恢复','本次远征结束'}) do
            assert((found[key]~=nil)==(expected[key]==true),tag..' unexpected '..key..': '..tostring(found[key]))
        end
        if can_start~=nil then assert(active_start==can_start,tag..' start availability') end
        if expected['此地灯路已恢复'] then assert(found['此地灯路已恢复']:find('击败渊脊长君',1,true) and found['此地灯路已恢复']:find('08:05',1,true)) end
        if expected['本次远征结束'] then assert(found['本次远征结束']:find('队伍团灭',1,true) and found['本次远征结束']:find('00:25',1,true)) end
        local lines={}
        for _,key in ipairs({'开始远征','准备出发','等待队友准备','此地灯路已恢复','本次远征结束'}) do
            if found[key] then lines[#lines+1]=found[key] end
        end
        samples=samples+1
        print(('PASS %02d P%d %s phase=%s expedition=%s enabled=%s text=%s')
            :format(samples,seat,tag,training.phase(),tostring(expedition),tostring(active_start),table.concat(lines,' | ')))
    end
    local function click(seat,caption)
        active=seat
        for _,w in ipairs(clients[seat].items) do
            if w.text==caption and visible(w) and w.parent.click and w.parent.enabled then w.parent.click(players[seat]);return end
        end
        error('no enabled button: '..caption)
    end
    local function read_text(seat,caption)
        for _,w in ipairs(clients[seat].items) do if visible(w) and w.text==caption then return true end end
        error('no visible text: '..caption)
    end
    local ready={['准备出发']=true}
    local wait={['等待队友准备']=true,['开始远征']=true}
    local start={['开始远征']=true}
    if expedition then
        snap(1,'choose_host',ready,false);snap(2,'choose_guest',ready,false)
        views[1].reset();snap(1,'reopen_role',ready,false)
        click(1,'选择闻烛');snap(1,'host_waits',wait,false)
        snap(2,'guest_still_choosing',ready,false)
        views[1].reset();snap(1,'reopen_wait',wait,false)
        click(2,'选择赫照')
        snap(2,'guest_cannot_start',start,false);snap(1,'all_chosen',start,true)
        read_text(1,'◆  铸辉币  59');read_text(2,'◆  铸辉币  241')
        click(1,'研习');snap(1,'research_tab',{},false)
        click(1,'查看引屑研')
        read_text(1,'灵屑研习');read_text(1,'灵屑吸取距离  +20%')
        read_text(1,'购买  ◆ 100');read_text(1,'铸辉币不足，还差 41 枚。')
        print('PASS research names: P1 wallet 59, P2 wallet 241, price 100, shortage 41, shard pickup radius +20%')
        click(1,'远征准备');snap(1,'back_to_camp',start,true)
        click(1,'开始远征')
        assert(roles[1].locking())
        snap(1,'confirming_roles',start,false)
        active=2;assert(roles[2].start(noop))
        assert(#acks==2)
        for _,m in ipairs(acks) do for peer=1,2 do role_bus[peer][m[1]](m[2],m[3]) end end
        roles[2].step()
        training.control_step()
    else
        snap(1,'training_prepare',{},false)
        assert(training.request(1,serial,'start'))
    end
    assert(training.phase()=='battle')
    snap(1,'battle',{},false);snap(2,'battle_other',{},false)
    if win and expedition then
        assert(not training.finish('win'))
        tick=9600
        assert(training.at_deadline() and training.phase()=='boss' and not training.finish('win'))
        snap(1,'boss_alive',{},false)
        tick=9700;defeated=true
    else tick=500 end
    assert(training.finish(win and 'win' or 'loss'))
    assert(not training.finish(win and 'loss' or 'win'))
    local outcome=expedition and {[win and '此地灯路已恢复' or '本次远征结束']=true} or {}
    if win and expedition then snap(1,'boss_death_scene',{},false) end
    for i=1,(win and expedition and 24 or 1) do training.control_step() end
    assert(training.phase()=='saving')
    for seat=1,2 do snap(seat,'saving',outcome,false) end
    active=1;training.control_step()
    bus.mifa_training_save_ack({match=training.state(2).match_id,attempt=1,status='submitted'},players[2])
    training.control_step()
    assert(training.phase()=='result')
    for seat=1,2 do
        snap(seat,'result',outcome,false);views[seat].reset();snap(seat,'reopen_result',outcome,false)
    end
    assert(training.request(1,serial,'return'))
    if expedition then snap(1,'return_to_camp',start,true) else snap(1,'return_to_training',{},false) end
end
round_test(true,true);round_test(true,false);round_test(false,true);round_test(false,false)
print(('PASS %d complete widget snapshots across expedition wins/losses and training controls'):format(samples))

