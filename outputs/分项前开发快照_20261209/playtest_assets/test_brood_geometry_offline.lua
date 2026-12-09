-- Replays the production BS_002 warning, damage and cleanup modules in a Lua 5.4 VM.
package.path='maps/EntryMap/script/?.lua;'..package.path
local Brood=require 'mifa_brood_attacks'
local Whirl=require 'mifa_owned_whirl'
local function near(a,b) return math.abs(a-b)<1e-6 end
local function point(x,y)
    local p={x=x,y=y,get_x=function()return x end,get_y=function()return y end}
    p.handle=p
    return p
end
local function actor(id,x,y)
    local a={id=id,life=1,x=x,y=y,facing=0,alive=true}
    a.unit={get_point=function() return point(a.x,a.y) end,get_facing=function() return a.facing end,
        set_facing=function(_,d) a.facing=d end}
    return a
end
local function room()
    local t={tick=0,round=1,marks={},events={},hits={},pending={},paid={},heroes={}}
    local layout={boundary={{-3000,-3000},{3000,-3000},{3000,3000},{-3000,3000}},
        wall_thickness=40,obstacles={},contains=function(x,y,r) return math.abs(x)<=3000-r and math.abs(y)<=3000-r end}
    t.world={layout=layout,point=point,tick=function()return t.tick end,round=function()return t.round end,
        record=function(name,detail) t.events[#t.events+1]={name,detail,t.tick} end}
    t.boss=actor(30,0,0)
    for i=1,4 do t.heroes[i]=actor(i,350,0) end
    local function eligible(a) return a and a.alive end
    t.combat={alive=eligible,targetable=eligible,heroes=function()return t.heroes end,nearest=function()return t.heroes[1] end,
        open_ranged=function(a,key) assert(a==t.boss and not t.pending[key] and not t.paid[key]);t.pending[key]=true;return true end,
        ranged=function(a,h,amount,key)
            assert(t.pending[key] and a==t.boss and eligible(h))
            t.hits[#t.hits+1]={tick=t.tick,seat=h.id,amount=amount};t.paid[key]=true
            return true
        end,
        close_ranged=function(_,key) assert(t.pending[key]);t.pending[key]=nil end}
    y3={particle={create=function(args)
        assert(#t.marks<180,'unbounded warning particles')
        local f={point=args.target,initial=args.target,kind=args.type}
        function f:set_point(p) self.point=p end
        function f:remove() assert(not self.removed,'effect freed twice');self.removed=true end
        t.marks[#t.marks+1]=f
        return f
    end}}
    local viewer={get_id=function()return 1 end}
    t.controls={};t.width,t.height,t.pan=1280,720,0
    function t.project(p)
        return point(t.width*.5+p.x*.36+p.y*.12+t.pan,t.height*.5-p.x*.07+p.y*.27)
    end
    local function widget(parent,kind)
        local c={parent=parent,kind=kind}
        function c:create_child(k) return widget(c,k) end
        function c:set_anchor(x,y) assert(x==.5 and y==.5) end
        function c:set_visible(v) assert(not self.removed);self.visible=v end
        function c:set_z_order(depth) assert(depth==10) end
        function c:set_intercepts_operations(v) assert(v==false);self.passthrough=true end
        function c:set_absolute_pos(x,y) self.x,self.y=x,y end
        function c:set_ui_size(w,h) self.w,self.h=w,h end
        function c:set_widget_relative_rotation(a) self.angle=a end
        function c:set_image(key) assert(key==106329) end
        function c:set_image_color(r,g,b,a) assert(a==255);self.rgb={r,g,b} end
        function c:remove() assert(not self.removed);self.removed=true end
        t.controls[#t.controls+1]=c
        return c
    end
    t.root={create_child=function(_,kind) return widget(nil,kind) end}
    t.combat.has_left=function(id) assert(id==1);return t.left end
    y3.player={with_local=function(fn) fn(viewer) end}
    y3.ui={get_ui=function(who,key) assert(who==viewer and key=='GameHUD');return t.root end,
        get_window_width=function()return t.width end,get_window_height=function()return t.height end}
    y3.point={get_by_handle=function(h) return h end}
    GameAPI={api_world_pos_to_camera_pos_2d=t.project,get_ui_resolution_y=function()return 1080 end}
    t.attacks=Brood.new(t.world,t.combat)
    function t:step(tick,allow) self.tick=tick;self.attacks.step(tick,allow~=false) end
    function t:removed()
        for _,f in ipairs(self.marks) do assert(f.removed,'orphan mark or whirl') end
        assert(not next(self.pending),'orphan hit receipt')
    end
    return t
end

local function tongue(direction,target_x,target_y,placements,expected,rock)
    local t=room()
    local a=t.attacks
    t.boss.facing=direction;t.heroes[1].x,t.heroes[1].y=target_x,target_y
    if rock then t.world.layout.obstacles={rock} end
    a.start(t.boss,1);t:step(17)
    assert(a.state().pending_count==0)
    t:step(18)
    local w=assert(a.state().warnings[1])
    assert(w.kind=='tongue' and w.fire_at==42 and near(w.dx^2+w.dy^2,1))
    assert(w.span>0 and w.span<=1080 and #w.marks>0)
    for seat,p in ipairs(placements) do
        t.heroes[seat].x,t.heroes[seat].y=p[1],p[2]
        t.heroes[seat].alive=p[3]~=false
    end
    t:step(41,false);assert(#t.hits==0)
    t:step(42,false)
    local actual={}
    for i,h in ipairs(t.hits) do actual[i]=h.seat end
    assert(#t.hits==#expected,('span=%.17g seats=%s expected=%s'):format(w.span,table.concat(actual,','),table.concat(expected,',')))
    for i,seat in ipairs(expected) do assert(t.hits[i].seat==seat and t.hits[i].amount==14) end
    assert(a.state().pending_count==0)
    a.clear('test_end');t:removed()
    return w
end
local max=tongue(0,.25,0,{{1080,82},{600,82.01},{-.01,0},{1080.01,0}},{1})
assert(near(max.dx,1) and near(max.span,1080))
local zero=tongue(90,0,0,{{0,0},{1000,0},{-82,800},{0,200,false}},{1,3})
assert(near(zero.dx,0) and near(zero.dy,1))
local rock=tongue(0,60,0,{{302,0},{302.01,0},{120,-82},{120,-82.01}},{1,3},{x=390,y=0,radius=60})
assert(near(rock.span,302))
print('Tongue: coincident and 0.25cm targets, 1080cm reach, 82cm edge, behind origin, rock clip at 302cm and dead target passed')

local function start_whirl(t)
    t.attacks.start(t.boss,2)
    t:step(18);t:step(42,false)
    t.hits={}
    t:step(112)
    local w=assert(t.attacks.state().warnings[1])
    assert(w.kind=='whirl' and w.fire_at==144 and w.group==2 and #w.marks==8)
    for _,f in ipairs(w.marks) do
        local radius=math.sqrt((f.initial.x-w.x)^2+(f.initial.y-w.y)^2)
        assert(math.abs(radius-165)<.001,'warning vertex radius')
    end
    return w
end
local t=room()
local w=start_whirl(t)
for tick=144,208 do
    local center=w.x+5*(tick-143)
    t.heroes[1].x,t.heroes[1].y=center,w.y
    t.heroes[2].x,t.heroes[2].y=center,w.y+165
    t.heroes[3].x,t.heroes[3].y=center,w.y+165.01
    t.heroes[4].alive=false
    t:step(tick,false)
end
assert(#t.hits==8 and t.attacks.state().shot_count==0)
for i,h in ipairs(t.hits) do
    assert(h.seat==1+(i-1)%2 and h.tick==144+16*math.floor((i-1)/2) and h.amount==7)
end
t:removed()
print('Whirl: eight warning vertices at 165cm, real windup 32 ticks, 5cm per step, seats at 0/165/165.01cm, four pulses per eligible seat in 64 ticks passed')

for _,when in ipairs({'warning','flight'}) do
    for _,reason in ipairs({'pause','phase','boss_dead','reset'}) do
        local q=room();start_whirl(q)
        if when=='flight' then q:step(144,false);assert(q.attacks.state().shot_count==1) end
        local before=#q.hits
        if reason=='pause' then q.attacks.set_paused(true)
        elseif reason=='phase' then q.attacks.change_phase(3)
        else q.attacks.clear(reason) end
        q:step(220,false);q:removed()
        assert(q.attacks.state().pending_count==0 and q.attacks.state().shot_count==0 and #q.hits==before)
        if reason=='pause' then
            q.attacks.set_paused(false);q:step(237);assert(q.attacks.state().pending_count==0)
            q:step(238);assert(q.attacks.state().pending_count==1)
        elseif reason=='reset' then
            q.round=2;q.tick=0;q.attacks.start(q.boss,1);q:step(18)
            local next_w=q.attacks.state().warnings[1]
            assert(next_w.group==1 and next_w.fire_at==42)
        end
        q.attacks.clear('finish');q:removed()
    end
end
print('Eight lifecycle cases: live warning / live whirl cancelled on pause, phase, boss death and reset; no later hits; fresh schedule after resume and new round passed')

local q=room()
local whirl=Whirl.new(q.world,q.combat)
q.world.layout.obstacles={{x=430,y=0,radius=60}}
whirl.start(q.boss,{group=1,x=330,y=0,dx=1,dy=0})
local function nohit() end
for i=1,12 do q.tick=i;whirl.step(i,nohit) end
assert(near(whirl.state().x,335),'rock stops travelling wind')
q.boss.alive=false;q.tick=13;whirl.step(13,nohit);assert(not whirl.state());q:removed()
print('Live whirl stops before a new blocker and owner death removes its particle passed')

local function line_is(t,line,x1,y1,x2,y2)
    local a,b=t.project(point(x1,y1)),t.project(point(x2,y2))
    assert(near(line[1],a.x) and near(line[2],a.y) and near(line[3],b.x) and near(line[4],b.y))
    assert(near(line[5],t.height/1080))
end
local function all_released(t)
    for _,c in ipairs(t.controls) do assert(c.passthrough and c.removed,'missing cleanup or input pass-through') end
end
local p=room()
p.world.layout.obstacles={{x=390,y=0,radius=60}}
p.attacks.start(p.boss,1);p:step(18)
local linewarn=p.attacks.state().warnings[1]
local lines=linewarn.hud_lines
assert(#lines==6 and near(linewarn.span,302))
line_is(p,lines[1],0,82,302,82);line_is(p,lines[2],0,-82,302,-82)
line_is(p,lines[3],302,82,302,-82);line_is(p,lines[4],0,-82,0,82)
line_is(p,lines[5],227,82*.48,302,0);line_is(p,lines[6],227,-82*.48,302,0)
local core,back=p.controls[3],p.controls[2]
assert(core.rgb[1]==255 and core.rgb[2]==158 and back.rgb[1]==30 and core.h==4 and back.h==8)
p.pan=54;p.width,p.height=936,540;p:step(19,false)
line_is(p,linewarn.hud_lines[1],0,82,302,82)
local endpoints=linewarn.hud_lines[1]
assert(near(core.x,(endpoints[1]+endpoints[3])/2) and near(core.y,(endpoints[2]+endpoints[4])/2))
assert(near(core.w,math.sqrt((endpoints[3]-endpoints[1])^2+(endpoints[4]-endpoints[2])^2)/.5))
p.attacks.set_paused(true);assert(not linewarn.hud_lines);all_released(p)
local ring=room()
local rw=start_whirl(ring)
local function circle_is(t,w)
    local lines=w.hud_lines;assert(#lines==24)
    for i,edge in ipairs(lines) do
        local a,b=(i-1)*2*math.pi/24,i*2*math.pi/24
        line_is(t,edge,w.x+165*math.cos(a),w.y+165*math.sin(a),w.x+165*math.cos(b),w.y+165*math.sin(b))
    end
end
circle_is(ring,rw)
ring:step(144,false)
local live=ring.attacks.state().shots[1];assert(not rw.hud_lines and near(live.x,rw.x+5));circle_is(ring,live)
ring.pan=-49;ring:step(145,false);assert(near(live.x,rw.x+10));circle_is(ring,live)
ring.left=true;ring:step(146,false);assert(not live.hud_lines and near(live.x,rw.x+15));all_released(ring)
ring.attacks.clear('reset');all_released(ring)
print('BS_002 native Image outline: 6 tongue segments align with clipped flat 82cm edges and endpoint; 24 closed 165cm whirl edges follow windup, travel, camera and resize; pause and viewer departure release all widgets')
