-- MP_001, the 20 Hz event window, combat deaths, XP drops, reward queues and HUD are production code.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Layout=require 'mifa_map_layout'
local Rite=require 'mifa_fire_rite'
local f=fixture(true,6400)
local w,c=f.world,f.c
w.layout=Layout
w.expedition=require('mifa_expedition').new(w,c)
local heroes={}
for seat=1,4 do heroes[seat]=f:hero(seat,seat*150,0) end
w.hero=function(id) return heroes[id].unit end
c.set_autocast(false)
local growth=require('mifa_progression').new(w,c,{pace='tuned'})
local success={}
w.on_fire_rite_success=function(fact) success[#success+1]=fact;growth.on_event_success(fact) end
local paused=false
w.choice_paused=function() return paused or growth.paused() end
local native_create=y3.particle.create
local effects={}
y3.particle.create=function(o)
    local fx=native_create(o)
    effects[#effects+1]=fx
    return fx
end
local e=Rite.new(w,c)
local function step(t)
    f.t=t
    e.before_combat()
    c.step()
    e.after_combat()
end
w.on_enemy_death=function(a,x,y)
    e.on_enemy_death(a,x,y)
    return growth.on_enemy_death(a,x,y)
end
e.start_round(w.expedition.population())
step(7999);assert(e.state().phase=='waiting' and #effects==0)
step(8000)
local s=e.state()
local center=assert(s.center)
assert(s.phase=='active' and s.total==8 and s.collected==0 and s.radius==300 and s.deadline==9200)
assert(s.participants==4 and #effects==17)
local rim={}
for i,fx in ipairs(effects) do
    rim[i]=fx
    assert(fx.alive)
    local p=fx.options.target
    local dist=((p:get_x()-center.x)^2+(p:get_y()-center.y)^2)^.5
    assert(math.abs(dist-(i==1 and 0 or 300))<.001)
end
local Widget={}
for _,method in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_absolute_pos','set_widget_relative_scale','set_widget_relative_rotation',
    'set_z_order'}) do Widget[method]=function() end end
function Widget:create_child() return setmetatable({visible=true},{__index=Widget}) end
function Widget:set_text(t) self.text=t end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
local viewer=1
y3.player.with_local=function(fn) fn({get_id=function() return viewer end}) end
y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
GameAPI={get_ui_resolution_y=function() return 900 end,get_random_int=function(_,hi) return hi end}
local camera_x,camera_y=center.x,center.y
w.point=function(x,y)
    local p=point(x,y)
    function p:get_z() return 0 end
    return p
end
y3.point={create=w.point,get_by_handle=function(p) return p end}
GameAPI.api_world_pos_to_camera_pos_2d=function(p)
    return point(800+p:get_x()-camera_x,450+(p:get_y()-camera_y)*.5)
end
local view=require('mifa_seal_view').new(w)
local tests={
    {310,0,290,0,'EN_001','南',true},{-290,0,-320,0,'EN_005','北',false},
    {0,310,0,300,'EN_012','西',true},{0,-290,0,-301,'EN_001','东',false},
}
local function aim(seat,kind,hx,hy,x,y)
    heroes[seat].unit.p=point(center.x+hx,center.y+hy)
    local body=unit(center.x+x,center.y+y)
    function body:set_reward_exp(amount) assert(amount==0) end
    local enemy=c.register_enemy(body,kind,10)
    assert(c.cast(heroes[seat],enemy))
    return enemy
end
local victims={}
for id,v in ipairs(tests) do
    victims[id]=aim(id,v[5],v[1],v[2],v[3],v[4])
    viewer=id;view.update(e.state())
    local hud=view.inspect()
    assert(hud.visible and hud.markers==1 and hud.seconds==60 and hud.title=='当前目标 · 献火镇域')
    assert(hud.ring.visible and hud.ring.cx==800 and hud.ring.cy==450)
    assert(math.abs(hud.ring.rx-300)<.001 and math.abs(hud.ring.ry-150)<.001,
        ('projected objective radii: %.4f, %.4f'):format(hud.ring.rx,hud.ring.ry))
    assert(hud.clock_text=='0 / 8  ·  剩余 01:00')
    assert(hud.lines[1]=='圈内击杀 · 圈心   '..v[6]..'  3 米')
end
camera_x=camera_x+2000;view.update(e.state());assert(not view.inspect().ring.visible)
camera_x=camera_x-2000;view.update(e.state());assert(view.inspect().ring.visible)
step(8001)
assert(e.state().collected==2 and #f:records('XP_ORB_DROP')==4 and #f:records('FIRE_RITE_KILL')==2)
local increments={0,0,0,0}
for _,k in ipairs(f:records('FIRE_RITE_KILL')) do increments[tonumber(k.player)]=increments[tonumber(k.player)]+1 end
assert(table.concat(increments,',')=='1,0,1,0')
local value=0
for _,r in ipairs(f:records('XP_ORB_DROP')) do value=value+tonumber(r.amount) end
assert(value==20)
for _,victim in ipairs(victims) do
    assert(victim.death_recorded and not e.on_enemy_death(victim,center.x,center.y))
    assert(not growth.on_enemy_death(victim,center.x,center.y))
end
assert(e.state().collected==2 and #f:records('XP_ORB_DROP')==4)
print('MEASURE deaths by seat at 290/320/300/301 cm: increments 1/0/1/0, 2/8, four normal shards worth 4/6/6/4')

paused=true
for _=1,20 do e.before_combat();e.after_combat() end
assert(e.state().tick==8001 and e.state().collected==2 and e.state().deadline==9200)
paused=false
local function kill_inside()
    local a=aim(1,'EN_001',310,0,290,0)
    step(f.t+1)
    assert(a.death_recorded)
    return a
end
for _=1,5 do kill_inside() end
assert(e.state().collected==7)
f.t=9199
kill_inside()
assert(e.state().phase=='success' and e.state().collected==8 and e.state().ended==9200)
view.update(e.state())
assert(view.inspect().title=='目标完成 · 献火镇域' and view.inspect().markers==0)
assert(not view.inspect().ring)
for _,fx in ipairs(rim) do assert(not fx.alive) end
assert(#success==1 and success[1].tick==9200 and #f:records('FIRE_RITE_END')==1)
growth.on_event_success(success[1]);growth.activate_pending()
for id=1,4 do
    local choice=growth.choice_state(id)
    assert(choice.batch_id=='r1.EV_004' and choice.event=='EV_004' and #choice.choices>0)
    assert(growth.submit(id,f.r,choice.batch_id,choice.reward_id,choice.choices[1].id,'ui'))
end
growth.on_event_success(success[1]);growth.activate_pending();step(9201)
assert(not growth.paused() and #f:records('FIRE_RITE_REWARD_QUEUED')==4 and #f:records('CHOICE_APPLIED')==4)
assert(#f:records('XP_ORB_DROP')==10 and #f:records('FIRE_RITE_KILL')==8)
print('PASS four local progress/direction HUDs and 300 cm rim; final kill at tick 9200 awards exactly once to each seat')

-- Closing the first trial and opening another must not allow a late death or an empty site to succeed.
local last=f:records('FIRE_RITE_END')[1]
assert(last.outcome=='success')
e.reset('retry',4);growth.reset()
f.t=8000;e.before_combat()
assert(e.state().phase=='active' and e.state().collected==0)
center=e.state().center
assert(not e.on_enemy_death(victims[1],center.x,center.y))
assert(not e.on_enemy_death({id=99,life=1,team='objective',kind='EN_001',death_recorded=true,
    round=f.r,death_tick=f.t,last_source=1},center.x,center.y))
assert(c.leave_seat(4,'native_disconnect'))
assert(e.state().total==8)
f.t=9200;e.after_combat();e.after_combat()
assert(e.state().phase=='timeout' and e.state().collected==0 and #success==1)
local fallback=Rite.new(w,c,{start_tick=1,deadline=5,candidates={Layout.regions.boss,Layout.obstacles[1],Layout.regions.event_east}})
f.t=1;fallback.before_combat()
assert(fallback.state().center.x==Layout.regions.event_east.x and fallback.state().total==6)
for _,reason in ipairs({'boss','round_ended','exit'}) do
    assert(fallback.state().phase=='active')
    local fx=effects[#effects];assert(fx.alive)
    fallback.clear(reason);fallback.clear(reason)
    assert(not fx.alive and fallback.state().total==0 and not fallback.state().center)
    fallback.reset('reopen',2);fallback.before_combat()
    assert(fallback.state().collected==0 and fallback.state().total==4)
end
fallback.reset('retry')
local impossible=Rite.new(w,c,{start_tick=1,deadline=5,candidates={Layout.regions.boss}})
impossible.before_combat();impossible.after_combat()
assert(impossible.state().phase=='unreachable' and not impossible.state().center and #success==1)
print('PASS timeout and invalid sites award zero; stale/duplicate deaths ignored; player departure preserves quota; fallback, exit and restart remove all marks')
