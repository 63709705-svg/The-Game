-- The two visible labels, the underlying rescue meter and charge removal are production code.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Ghost,Rescue,View=require 'mifa_ghost',require 'mifa_rescue',require 'mifa_rescue_view'
local Flow=require 'mifa_flow_text'
local function noop()end
local active=1
local people,widgets={},{}
for id=1,2 do people[id]={handle=id,is_alive=function()return true end,get_id=function()return id end};widgets[id]={} end
local W={}
function W:create_child(kind)local w=setmetatable({kind=kind,parent=self,owner=self.owner,visible=true},{__index=W});table.insert(widgets[self.owner],w);return w end
function W:set_text(t)self.text=t end
function W:set_visible(v)self.visible=v end
function W:is_visible()return self.visible end
function W:remove()self.visible=false end
for _,key in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color','set_absolute_pos',
 'set_widget_relative_scale','set_widget_relative_rotation','set_widget_absolute_rotation','set_intercepts_operations','set_widget_absolute_scale'}) do W[key]=noop end
local roots={}
for i=1,2 do roots[i]=setmetatable({owner=i,visible=true},{__index=W}) end
y3.player.with_local=function(fun)fun(people[active])end
y3.game.set_object_color=noop
y3.ui={get_ui=function(p)return roots[p:get_id()] end,get_window_width=function()return 1280 end,get_window_height=function()return 720 end}
y3.point={get_by_handle=function(p)return p end};GameAPI={get_ui_resolution_y=function()return 1080 end,api_world_pos_to_camera_pos_2d=function(p)return point(640+p:get_x()/8,360+p:get_y()/8)end}
local serial=30
local function native(u)
    serial=serial+1;u.id=serial
    function u:get_id()return self.id end
    function u:get_key()return 200801 end
    function u:set_point(p)self.p=p end
    function u:reborn(p)self.p=p;self.hp=self:get_attr('最大生命')end
    function u:add_state(k)self.flags[k]=true end
    function u:remove_state(k)self.flags[k]=nil end
    u.set_name,u.set_name_show_type,u.set_blood_bar_type,u.set_alert_range=noop,noop,noop,noop
    return u
end
y3.unit={create_unit=function(_,_,p)return native(unit(p:get_x(),p:get_y()))end}
local function count(id,part)
    local n=0;for _,w in ipairs(widgets[id]) do if w.visible and w.text and w.text:find(part,1,true) then n=n+1 end end
    return n
end
local f=fixture(false);local w,c=f.world,f.c;c.set_autocast(false)
local h1,h2=f:hero(1,0,0),f:hero(2,120,0)
for i,h in ipairs({h1,h2}) do h.player=people[i];native(h.unit) end
w.roster=function()return {1,2}end;w.managed_round=true
local ghost,rescue=Ghost.new(w,c),Rescue.new(w,c)
local views={View.new(w),View.new(w)};local feed=0
local function draw() for i=1,2 do active=i;views[i].update(rescue.state()) end;active=1 end
w.on_hero_death=ghost.enter
w.on_hero_revive=function(h)rescue.on_revive(h.id);ghost.release(h,'revived')end
w.on_rescue=function(h)
    feed=feed+1
    for i=1,2 do active=i;views[i].revived(h)end;active=1
end
local function step(n)for _=1,n do f.t=f.t+1;rescue.expire_shields();rescue.step();draw()end end
local e=f:enemy(5,0)
ghost.enter(h1);draw();assert(not ghost.unit(1) and count(1,Flow['death.soul'])==0)
assert(c.melee(e,h1,2000,200));draw()
assert(ghost.unit(1) and count(1,Flow['death.soul'])==1 and count(1,'移动和拾取灵屑')==1 and count(2,Flow['death.soul'])==0)
ghost.enter(h1);draw();assert(count(1,Flow['death.soul'])==1)
step(59);assert(rescue.state().targets[1].progress==59 and feed==0 and count(1,Flow['revive.ready'])==0)
h2.unit.p=point(600,0);step(1)
assert(rescue.state().targets[1].progress==0 and feed==0)
h2.unit.p=point(120,0);step(60)
assert(h1.unit:get_hp()==50 and feed==1 and not ghost.unit(1) and count(1,Flow['death.soul'])==0)
for i=1,2 do assert(count(i,'P1 '..Flow['revive.ready']..' · 恢复后生命 50')==1)end
-- The notice must show the locked HP even if the player is healed again while it is on screen.
h1.unit:set_hp(83);draw();assert(count(1,'恢复后生命 50')==1 and count(1,'恢复后生命 83')==0)
step(40);for i=1,2 do assert(count(i,Flow['revive.ready'])==0) end
h1.unit:set_attr('最大生命',250);h1.unit:set_hp(250)
assert(c.melee(e,h1,2000,200));step(60)
assert(h1.unit:get_hp()==125 and feed==2 and rescue.state().remaining==0)
for i=1,2 do assert(count(i,'恢复后生命 125')==1)end
step(41);assert(c.melee(e,h1,2000,200));step(65)
assert(rescue.state().remaining==0 and feed==2 and count(1,'额度已用尽')==1 and count(1,Flow['death.soul'])==0 and count(1,'移动和拾取灵屑')==1 and count(1,Flow['revive.ready'])==0)
ghost.release(h1,'left');h1.departed=true;draw()
assert(count(1,Flow['death.soul'])==0 and count(1,Flow['revive.ready'])==0)
for i=1,2 do active=i;views[i].reset()end;active=1
ghost.reset();rescue.reset();draw()
assert(count(1,Flow['death.soul'])==0 and count(1,Flow['revive.ready'])==0)
print('PASS local-only soul: alive rejected, ghost shown exactly once, peer has no owner line, cleared on revival/reopen.')
print('PASS rescue eligibility: 59 ticks silent, outside reset, exactly 60 grants once, old charge unspent on interruption, zero charges rejects.')
print('PASS successful automatic revival: both views show P1, 50 and 125 actual HP; later heal leaves original notice unchanged, 40 ticks retires it.')


-- Only a confirmed callback shows success. Missing optional health has no numeric suffix.
views[1].revived(nil);views[1].revived({id=1});draw();assert(count(1,Flow['revive.ready'])==0)
local sample={id=1,unit={get_point=function()return point(0,0)end}}
for _,mode in ipairs({'missing','nil-result','zero'}) do
    if mode=='nil-result' then sample.unit.get_hp=function()return nil end end
    if mode=='zero' then sample.unit.get_hp=function()return 0 end end
    active=1;views[1].revived(sample);draw()
    assert(count(1,Flow['revive.ready'])==1 and count(1,'恢复后生命')==(mode=='zero' and 1 or 0))
    if mode=='zero' then assert(count(1,'恢复后生命 0')==1) end
    views[1].reset();draw()
end
print('PASS missing hero/unit suppressed; missing get_hp or nil value emits no numeric suffix; reported zero is shown as 0.')
