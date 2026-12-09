-- From the project directory: lua5.4 playtest_assets/test_boss_attacks_offline.lua
package.path='maps/EntryMap/script/?.lua;'..package.path
arg=arg or {}
local function noop() end
local handles={}
local function handle()
    local f={removed=false,speed=1}
    f.set_point,f.set_height,f.set_facing=noop,noop,noop
    function f:set_animation_speed(speed) self.speed=speed end
    function f:remove() assert(not self.removed);self.removed=true end
    handles[#handles+1]=f
    return f
end
local previewed
package.loaded.mifa_boss_attacks_view={new=function()
    return {warning=function(s)s.arrow=handle()end,draw=noop,release_warning=function(s)s.arrow:remove();s.arrow=nil end,
        fire=function(s)s.arrow:remove();s.arrow=nil;s.fx=handle()end,move=noop,finish=function(s)s.fx:remove();s.fx=nil end,
        cue=noop,stop_audio=noop,prepare=noop,clear_warning_pool=noop,reveal_fan=noop,warning_arrow=noop,
        can_preview_fan=function()return true end,preview_fan=function(lanes)previewed=lanes end,preview_tracking=noop}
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
hero.y=140
a.start(source,1);step(11)
assert(previewed and #previewed==3 and previewed[2].dy>.1 and not previewed[2].key)
assert(a.state().pending_count==0 and a.state().shot_count==0 and not next(receipts) and #handles==0)
hero.y=0
step(1)
local original=a.state().warnings
assert(#original==3 and original[2].fire_at==40 and close(original[2].dy,0))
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
local writes=0
local function widget()
    local w=setmetatable({removed=false},{__index=function()return noop end})
    function w:create_child(kind)local child=widget();child.parent=self;child.kind=kind;return child end
    function w:set_ui_size(x,y)self.width,self.height=x,y;writes=writes+1 end
    function w:set_image(key)self.image=key end
    function w:set_image_color(r,g,b,a)self.tint={r,g,b,a} end
    function w:set_text(s)self.caption=s end
    function w:set_absolute_pos(x,y)self.x,self.y=x,y;writes=writes+1 end
    function w:set_widget_relative_scale(x,y)self.sx,self.sy=x,y;writes=writes+1 end
    function w:set_widget_relative_rotation(angle)self.angle=angle;writes=writes+1 end
    function w:set_visible(value)self.visible=value end
    function w:set_z_order(value)self.z_order=value end
    function w:remove()assert(not self.removed);self.removed=true end
    widgets[#widgets+1]=w
    return w
end
local root=widget()
local width,height=1280,720
y3={player={with_local=function(fn)fn({})end},ui={get_ui=function()return root end,
    get_window_height=function()return height end,get_window_width=function()return width end},
    point={get_by_handle=function(p)return p end},particle={create=handle}}
local projections,camera_shift=0,0
GameAPI={api_world_pos_to_camera_pos_2d=function(p)
    projections=projections+1
    if camera_shift~=0 then return point(p:get_x()+camera_shift,p:get_y()) end
    return p
end,get_ui_resolution_y=function()return 1080 end}
local render=require('mifa_boss_attacks_view').new{point=point,record=noop}
local function prewarm(steps)
    for _=1,steps do
        local count=#widgets
        render.prepare()
        assert(#widgets-count<=3,'prewarm budget')
    end
end
local function check_barrage(s)
    local ratio=height/1080
    for i,side in ipairs({0,1,-1}) do
        local w=s.edges[i]
        assert(w.kind=='Image' and w.image==106329 and table.concat(w.tint,',')=='255,158,44,255')
        if side~=0 then
            local back=assert(s.group_ui.edge_backs[i])
            assert(back.image==106329 and table.concat(back.tint,',')=='30,22,32,255')
            assert(back.x==w.x and back.y==w.y and back.angle==w.angle and back.width==w.width)
            assert(close(back.height,8),'dark backing changes width only across the boundary')
        end
        local x=s.x-s.dy*s.radius*side+s.dx*s.span/2
        local y=s.y+s.dx*s.radius*side+s.dy*s.span/2
        assert(close(w.x,x) and close(w.y,y),'capsule center and boundaries')
        assert(math.abs(w.width*ratio-s.span)<.001 and close(w.height,4),'solid image ends at the projected cap')
        assert(close(w.angle,-math.deg(math.atan(s.dy,s.dx))),'line rotation')
    end
    assert(#s.edges==11)
    for i=4,11 do assert(s.edges[i].image==106329 and close(s.edges[i].height,3),'rounded cap') end
end
local function lane(deg)
    local radians=math.rad(deg)
    return {x=3110,y=1300,dx=-math.cos(radians),dy=math.sin(radians),radius=47,span=1830,kind='barrage'}
end
local function barrage(deg)
    local s=lane(deg)
    render.warning(s)
    assert(s.hud_created==0 and s.group_ui.root.visible)
    return s
end
local camp_count=#widgets
for _=1,60 do
    local before=#widgets
    render.prepare(true)
    assert(#widgets-before<=1,'camp or early field allocated more than one widget')
end
assert(#widgets-camp_count==43,'camp prewarms precisely the first three native lanes and their shared layer')
local preview={lane(-24),lane(0),lane(24)}
assert(render.can_preview_fan(1,3))
render.preview_fan(preview)
local layer=preview[1].group_ui.root.parent
assert(not layer.visible and layer.z_order<13,'prepositioned fan is hidden under the local-seat badges')
for _,s in ipairs(preview) do assert(s.group_ui.root.parent==layer and s.group_ui.root.visible);check_barrage(s) end
prewarm(6) -- A fourth lane finishes between hidden projection and the authoritative lock.
local fan={}
for i,deg in ipairs({-23,1,25}) do -- The actual aim can move after the hidden preview.
    local s=barrage(deg)
    assert(s.group_ui==preview[i].group_ui and s.hud_prepared==1,'a newly allocated group displaced a previewed lane')
    check_barrage(s);fan[#fan+1]=s
end

assert(not layer.visible,'one lane became visible before the whole volley was committed')
render.reveal_fan()
assert(layer.visible)
local before_draw=writes
local before_project=projections
for _,s in ipairs(fan) do render.draw(s) end
assert(writes==before_draw,'unchanged camera triggered geometry writes')
assert(projections-before_project==4*#fan,'unchanged fan reprojected the caps')
camera_shift=15
local old_x=fan[2].edges[2].x
render.draw(fan[2])
assert(close(fan[2].edges[2].x,old_x+15),'same-size camera pan did not move the boundary')
camera_shift=0
width,height=1920,1080
for _,s in ipairs(fan) do render.draw(s);check_barrage(s);render.release_warning(s) end
prewarm(80)
local warmed=#widgets
for i,deg in ipairs({-38,-18,0,18,38}) do fan[i]=barrage(deg);check_barrage(fan[i]) end
assert(not layer.visible);render.reveal_fan();assert(layer.visible)
local target=actor(1,42,85);target.unit.actor=target
local warning={x=0,y=0,dx=1,dy=0,radius=51,span=171,kind='tracking',target=target,target_id=target.id}
render.preview_tracking(warning)
assert(warning.group_ui.root.visible and not warning.group_ui.layer.visible)
render.warning(warning)
assert(warning.hud_created==0 and warning.group_ui.layer.visible and warning.hud_prepared==1)
assert(#warning.edges==13 and #warning.group_ui.edge_backs==13 and warning.edges[1].height==4)
assert(warning.edges[12].angle==-warning.edges[13].angle and warning.group_ui.layer.z_order>17)
assert(warning.lock_label.caption=='追踪锁定 P1' and warning.lock_label.x==42 and warning.lock_label.y==259)
target.x,target.y=80,-174
render.draw(warning)
assert(warning.lock_label.x-77>171+51,'target plate covers the straight run or far cap')
target.x,target.y=144,155
render.draw(warning)
assert(warning.reticle.x==144 and warning.reticle.y==155 and warning.lock_label.x==144 and warning.lock_label.y==329)
assert(warning.group_ui.label_back.x==144 and warning.group_ui.label_back.y==329)
local group=warning.group_ui
render.release_warning(warning)
assert(not group.layer.visible and not group.root.removed)
warning.target_id=2
render.warning(warning)
assert(warning.group_ui==group and group.layer.visible and warning.lock_label.caption=='追踪锁定 P2')
warning.key,warning.source='test.track',source
render.fire(warning)
assert(group.in_flight and not group.lock_label.visible and not group.edges[2].visible and group.layer.visible)
warning.x,warning.y,warning.dx,warning.dy=96,33,0,1
render.move(warning)
assert(warning.edges[1].x==96 and warning.edges[1].y==-7 and close(warning.edges[1].angle,-90),
    ('flight shaft x=%s y=%s angle=%s'):format(warning.edges[1].x,warning.edges[1].y,warning.edges[1].angle))
assert(warning.edges[12].tint[2]==210 and warning.edges[13].tint[2]==210)
render.finish(warning)
assert(not group.layer.visible and not group.in_flight and group.edges[2].visible)
assert(group.edges[12].tint[2]==117 and group.lock_label.visible)
for _,s in ipairs(fan) do render.release_warning(s) end
assert(#widgets==warmed and warmed-1==133,'complete pooled allocation independent of repeated volleys')
render.clear_warning_pool()
for _,w in ipairs(widgets)do assert(w==root or w.removed)end
print('Renderer: registered solid images reach projected caps; 3/5-lane lock, both camera sizes, tracked seat and directional chevron; 133 pooled controls')
prewarm(2)
render.clear_warning_pool()
for _,w in ipairs(widgets)do assert(w==root or w.removed,'partially prepared backing leaked')end

for _,seats in ipairs({1,4}) do
    for _=1,seats do -- Each client owns its own local warning pool.
        local early=A.new({point=point,tick=function()return 0 end},{})
        for i=1,2 do
            for _=1,(i==1 and 7 or 60) do early.prepare_intro() end
            local count=#widgets
            if i==2 then
                early.start(source,1)
                assert(#widgets==count and not widgets[count].removed,'boss arrival discarded camp-prepared controls')
            end
            early.clear(i==1 and 'round_ended' or 'reset')
            for _,w in ipairs(widgets) do assert(w==root or w.removed,'early defeat or reset leaked a warning control') end
        end
    end
end
print('Camp: one control per callback, cap of three lanes, pool order survived fourth-lane arrival; pre-boss exit, restart and clear passed for 1/4 local pools')
