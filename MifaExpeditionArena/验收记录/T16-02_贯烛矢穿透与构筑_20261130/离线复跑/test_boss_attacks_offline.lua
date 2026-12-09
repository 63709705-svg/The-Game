-- From the project directory: lua5.4 playtest_assets/test_boss_attacks_offline.lua
package.path='maps/EntryMap/script/?.lua;'..package.path
arg=arg or {}
local function noop() end
local handles={}
local function handle()
    local f={removed=false,speed=1}
    function f:set_animation_speed(speed) self.speed=speed end
    function f:remove() assert(not self.removed);self.removed=true end
    handles[#handles+1]=f
    return f
end
package.loaded.mifa_boss_attacks_view={new=function()
    return {warning=function(s)s.arrow=handle()end,draw=noop,release_warning=function(s)s.arrow:remove();s.arrow=nil end,
        fire=function(s)s.arrow:remove();s.arrow=nil;s.fx=handle()end,move=noop,finish=function(s)s.fx:remove();s.fx=nil end,
        cue=noop,stop_audio=noop,prepare=noop,clear_warning_pool=noop}
end}
local A=require 'mifa_boss_attacks'
local terrain=require('mifa_spitter').first_terrain
local function close(a,b) return math.abs(a-b)<1e-7 end
assert(close(A.first_contact(0,0,120,0,60,10,0,0,10),.5),'tangent edge')
assert(not A.first_contact(0,0,120,0,60,10.01,0,0,10),'outside edge')
assert(A.first_contact(0,0,80,0,40,-30,0,60,5),'crossing player between samples')
assert(A.first_contact(0,0,0,0,0,0,0,0,5)==0,'overlapping origin')
local layout={contains=function(x,y,r)return math.abs(x)<3200-r and math.abs(y)<3200-r end,wall_thickness=40,
    boundary={{-3200,-3200},{3200,-3200},{3200,3200},{-3200,3200}},obstacles={}}
local d,kind=terrain(layout,3100,0,140,0,10)
assert(kind=='wall' and close(d,.5),'swept wall')
layout.obstacles={{x=110,y=0,radius=20}}
d,kind=terrain(layout,0,0,200,0,10)
assert(kind=='rock' and close(d,.4),'swept rock')
layout.obstacles={}
local function actor(id,x,y)
    return {id=id,life=1,x=x,y=y,unit={get_point=function(self)
        local a=self.actor
        return {get_x=function()return a.x end,get_y=function()return a.y end}
    end,set_facing=noop}}
end
local source=actor(10,0,0)
local hero=actor(1,700,0)
local second=actor(2,700,0)
for _,a in ipairs({source,hero,second}) do a.unit.actor=a end
local tick,round,events,receipts,hits=0,1,{},{},{}
local function eligible(a)return not a.dead end
local combat={alive=eligible,targetable=eligible,heroes=function()return {second,hero}end,
    nearest=function()if eligible(hero)then return hero elseif eligible(second)then return second end end,
    open_ranged=function(s,key) assert(not receipts[key] and not hits[key]);receipts[key]=s;return true end,
    ranged=function(s,h,n,key) assert(s==receipts[key]);receipts[key]=nil;hits[key]=h.id;return true end,
    close_ranged=function(_,key)receipts[key]=nil end}
local world={tick=function()return tick end,round=function()return round end,layout=layout,boss_action=noop,
    record=function(e,msg) events[#events+1]={e,msg} end}
local a=A.new(world,combat)
local function step(n,allow)for _=1,n do tick=tick+1;a.step(tick,allow~=false) end end
local function seen(name,kind,key)
    for _,v in ipairs(events) do
        if v[1]==name and v[2]:find('key='..key..' ',1,true) and v[2]:find(kind,1,true)then return true end
    end
end
a.start(source,1);step(12)
local original=a.state().warnings
assert(#original==3 and original[2].fire_at==40)
step(27);assert(a.state().shot_count==0)
step(1);assert(a.state().shot_count==3 and hits[original[2].key]==nil)
step(23);assert(hits[original[2].key]==1,'stable equal-distance hero ID')
step(23);local before=a.state()
assert(before.shot_count>0 and before.pending_count==3)
local survivor=before.shots[1].key
local cancelled=before.warnings[1].key
a.change_phase(3);a.change_phase(3)
assert(a.state().pending_count==0 and a.state().shot_count==before.shot_count and receipts[survivor])
assert(seen('BOSS_WARN_CANCEL','reason=phase',cancelled))
step(12);local hybrid=a.state();assert(hybrid.pending_count==6 and hybrid.homing_count==1)
local tracked=hybrid.warnings[6].key
a.set_paused(true)
for _,h in ipairs(handles)do if not h.removed then assert(h.speed==0) end end
for _=1,5 do a.step(tick,true) end
assert(hybrid.warnings[6].fire_at==a.state().warnings[6].fire_at)
a.set_paused(false);step(36)
local flight=a.state()
assert(seen('BOSS_FIRE','kind=tracking',tracked) and flight.shot_count>0 and flight.homing_count==1)
hero.y=350
step(14);local turned
for _,s in ipairs(a.state().shots)do if s.key==tracked then turned=s end end
assert(turned and turned.dy>.01,'homing turn')
hero.life=hero.life+1
step(1);assert(seen('BOSS_SHOT_END','reason=target_invalid',tracked) and not receipts[tracked])
second.dead,hero.dead=true,true
step(180);assert(a.state().pending_count==0 and a.state().shot_count==0 and not next(receipts))
hero.dead=false;step(1);assert(a.state().pending_count>0)
source.dead=true;step(1)
assert(a.state().pending_count==0 and a.state().shot_count==0 and not next(receipts))
for _,h in ipairs(handles)do assert(h.removed,'orphaned warning or projectile') end
source.dead=false;round=2;a.start(source,1);step(12)
assert(a.state().warnings[1].key:match('^r2%.'))
a.clear('reset');assert(a.state().pending_count==0 and a.state().shot_count==0)
print('Swept hero/terrain contact, stable tie, pending/flight split, direct stage skip, tracking, pause, death and restart passed')

-- Exercise the real warning renderer with a deterministic orthographic camera.
package.loaded.mifa_boss_attacks_view=nil
local function point(x,y)
    local p={get_x=function()return x end,get_y=function()return y end}
    p.handle=p
    return p
end
local widgets={}
local function widget()
    local w=setmetatable({removed=false},{__index=function()return noop end})
    function w:create_child()return widget()end
    function w:set_text(s)self.caption=s end
    function w:set_absolute_pos(x,y)self.x,self.y=x,y end
    function w:set_visible(value)self.visible=value end
    function w:remove()assert(not self.removed);self.removed=true end
    widgets[#widgets+1]=w
    return w
end
local root=widget()
y3={player={with_local=function(fn)fn({})end},ui={get_ui=function()return root end,
    get_window_height=function()return 1080 end,get_window_width=function()return 1920 end},
    point={get_by_handle=function(p)return p end},particle={create=handle}}
GameAPI={api_world_pos_to_camera_pos_2d=function(p)return p end,get_ui_resolution_y=function()return 1080 end}
local render=require('mifa_boss_attacks_view').new{point=point}
local target=actor(1,42,85);target.unit.actor=target
local warning={x=0,y=0,dx=1,dy=0,radius=51,span=171,kind='tracking',target=target}
render.warning(warning)
assert(warning.lock_label.caption=='追踪锁定' and warning.lock_label.x==42 and warning.lock_label.y==212)
target.x,target.y=144,155
render.draw(warning)
assert(warning.reticle.x==144 and warning.reticle.y==155 and warning.lock_label.x==144 and warning.lock_label.y==282)
local group=warning.group_ui
render.release_warning(warning)
assert(not group.root.visible and not group.root.removed)
render.warning(warning)
assert(warning.group_ui==group and group.root.visible)
render.release_warning(warning)
render.clear_warning_pool()
for _,w in ipairs(widgets)do assert(w==root or w.removed)end
print('Native renderer binding: capsule edges, moving tracking label/foot ring and full warning teardown passed')
