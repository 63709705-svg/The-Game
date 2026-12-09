-- Run the real camp menu and role sync endpoints with isolated local widget trees.
local Menu,Roles=require 'mifa_meta_view',require 'mifa_roles'
local function noop() end
local widgets,roots,viewers,menus,roles,channels={},{},{},{},{},{}
local viewer,round,phase,sent=1,1,'prepare',0
local Widget={}
function Widget:create_child(kind)
    local w=setmetatable({kind=kind,parent=self,owner=self.owner},{__index=Widget})
    w.handle=w;table.insert(widgets[self.owner],w)
    return w
end
function Widget:set_visible(b) self.visible=b end
function Widget:is_visible() return self.visible~=false end
function Widget:add_local_event(_,fn) self.click=fn end
function Widget:set_text(s) self.text=s end
function Widget:set_button_enable(b) self.enabled=b end
function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function Widget:get_absolute_x() return self.x or 0 end
function Widget:get_absolute_y() return self.y or 0 end
for _,k in ipairs({'set_ui_size','set_anchor','set_intercepts_operations','set_font_size','set_text_alignment',
    'set_text_color','set_widget_relative_scale','set_image','set_show_room_background_color'}) do Widget[k]=noop end
local function visible(w)
    while w do if not w:is_visible() then return false end;w=w.parent end
    return true
end
for i=1,2 do
    widgets[i],channels[i]={},{}
    roots[i]=setmetatable({owner=i},{__index=Widget})
    viewers[i]={get_id=function()return i end}
end
y3={ui={get_ui=function(p)return roots[p:get_id()] end,get_window_width=function()return 1280 end,
    get_window_height=function()return 720 end},player={with_local=function(fn)fn(viewers[viewer])end},
    sync={onSync=function(name,fn)channels[viewer][name]=fn end,send=function(name,data)
        sent=sent+1;local sender=viewer
        for i=1,2 do viewer=i;channels[i][name](data,viewers[sender]) end
        viewer=sender
    end}}
GameAPI={get_ui_resolution_y=function()return 1080 end}
local function state(id)return {round=round,phase=phase,match_id='bios',host=1,can_start=id==1 and roles[id].ready()} end
local function fresh(i)
    viewer=i
    menus[i]=Menu.new({roles=roles[i],snapshot=state,meta_snapshot=function()return {status='loading'} end,
        meta_request=function()error('preview wrote account')end,record=noop},function()error('preview started game')end)
end
for i=1,2 do
    viewer=i;roles[i]=Roles.new{round=function()return round end,phase=function()return phase end,
        online=function(n)return n<=2 end,apply=noop,record=noop}
    fresh(i)
end
local function screen(i)
    viewer=i;menus[i].show(viewers[i],state(i));return menus[i].inspect()
end
local function press(i,name)
    local s=screen(i);local b=s.buttons[name]
    assert(b and b.visible and b.enabled,name..' not usable');b.handle.click(viewers[i])
    return screen(i)
end
local function textset(i)
    local set={};for _,w in ipairs(widgets[i]) do if w.text and visible(w) then set[w.text]=true end end;return set
end
local function page(i,index,known)
    local t=textset(i);local status=index<=2 and '可选角色' or '暂未开放'
    local progress=('%s　·　%d / 16'):format(status,index)
    assert(t['人物资料'] and t[progress] and t['返回选角'])
    local prose,name
    for text in pairs(t) do
        if text:find('。',1,true) then assert(not prose);prose=text
        elseif text~='' and utf8.len(text)==2 then assert(not name);name=text end
    end
    assert(name and prose)
    if known then assert(name==known) end
    print(('PAGE|%d|CH_%03d|%s|%s|%s'):format(i,index,name,status,prose))
end
assert(screen(1).tab=='roles' and screen(2).tab=='roles' and not roles[1].ready())
press(1,'open_bios');page(1,1,'闻烛')
for i=2,16 do press(1,'next_bio');page(1,i) end
press(1,'next_bio');page(1,1,'闻烛');press(1,'previous_bio');page(1,16,'灯蜃')
assert(sent==0 and screen(2).tab=='roles' and not roles[1].chosen(1) and not roles[2].chosen(2))
local blocked=screen(1)
for _,id in ipairs({'CH_001','CH_002','start','buy'}) do
    assert(not blocked.buttons[id].visible and not blocked.buttons[id].enabled)
    blocked.buttons[id].handle.click(viewers[1])
    assert(screen(1).tab=='bios' and sent==0)
end
assert(not blocked.buttons.CH_003 and not blocked.buttons.CH_016)
press(1,'close_bios');press(1,'CH_002');press(2,'CH_001')
assert(sent==2 and roles[1].ready() and roles[2].ready())
press(1,'select_role');press(1,'open_bios');page(1,2,'赫照')
press(2,'select_role');press(2,'open_bios');page(2,1,'闻烛')
press(1,'next_bio');page(1,3,'弦舟');page(2,1,'闻烛')
press(2,'previous_bio');page(2,16,'灯蜃');page(1,3,'弦舟')
for i=1,2 do
    assert(roles[i].get(1)=='CH_002' and roles[i].get(2)=='CH_001' and roles[i].ready())
end
assert(sent==2 and press(1,'close_bios').tab=='roles')
press(1,'open_bios');page(1,2,'赫照')
phase='battle';assert(not screen(1).visible and not screen(2).visible)
phase,round='prepare',2;assert(screen(1).tab=='prepare' and screen(2).tab=='prepare')
press(2,'select_role');press(2,'open_bios');page(2,1,'闻烛')
assert(sent==2)
print('PASS 16 original pages; 14 preview-only; wrap both ways; pre-choice and prepared peers isolated; stale clicks rejected; new round resets page')
