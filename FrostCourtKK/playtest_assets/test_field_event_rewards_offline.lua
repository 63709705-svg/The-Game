-- One ordinary expedition can award both objectives. Exercise the real event clock, HUD and four reward queues.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local f=fixture(true,6400)
local w,c=f.world,f.c
w.layout=require 'mifa_map_layout'
w.expedition=require('mifa_expedition').new(w,c)
w.hero=function(id) return c.hero(id).unit end
local growth=require('mifa_progression').new(w,c,{pace='tuned'})
w.on_nightspores_success=growth.on_event_success
w.choice_paused=growth.paused
local spores=require('mifa_nightspores').new(w,c)
local players={}
for seat=1,4 do
    players[seat]=f:hero(seat)
    assert(c.apply_upgrade(players[seat],'SP_010'))
end
spores.start_round(w.expedition.population())
local function choose_all(event,rank)
    local batch=('r1.%s'):format(event)
    local refs={}
    for seat=1,4 do
        local s=growth.choice_state(seat)
        assert(s.active and s.event==event and s.batch_id==batch and #growth.queue(seat)==1)
        refs[seat]=s.reward_id
        assert(growth.submit(seat,f.r,batch,s.reward_id,'AU_022','ui'))
        assert(players[seat].build.AU_022==rank)
    end
    assert(not growth.paused())
    for seat=1,4 do
        local _,why=growth.submit(seat,f.r,batch,refs[seat],'AU_022','ui')
        assert(why=='already_submitted' and players[seat].build.AU_022==rank)
    end
end
f.t=w.expedition.seal_deadline
local seal_fact={round=f.r,event='EV_002',tick=f.t}
growth.on_seal_success(seal_fact);growth.activate_pending();choose_all('EV_002',1)
assert(#f:records('SEAL_REWARD_QUEUED')==4)

-- Retain the last rendered labels on local UI doubles, including each viewer's compass heading.
local function noop() end
local Widget={}
for _,method in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_absolute_pos','set_widget_relative_scale'}) do Widget[method]=noop end
function Widget:create_child() return setmetatable({visible=true},{__index=Widget}) end
function Widget:set_text(t) self.text=t end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
local viewer=1
y3.player.with_local=function(fn) fn({get_id=function() return viewer end}) end
y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
GameAPI={get_ui_resolution_y=function() return 900 end}
local view=require('mifa_seal_view').new(w)
f.t=w.expedition.spores_start
spores.before_combat()
local state=spores.state()
assert(state.phase=='active' and state.total==16)
local offsets={{-60,0,'北'},{0,-60,'东'},{60,0,'南'},{0,60,'西'}}
for seat=1,4 do
    viewer=seat
    local m=state.targets[seat]
    local offset=offsets[seat]
    players[seat].unit.p=point(m.x+offset[1],m.y+offset[2])
    view.update(state)
    local hud=view.inspect()
    assert(hud.markers==1 and hud.title=='当前目标 · 拾集夜孢' and hud.seconds==90)
    assert(hud.clock_text=='0 / 16  ·  剩余 01:30')
    assert(hud.lines[1]=='最近夜孢   '..offset[3]..'  1 米')
end
for _=1,4 do
    local remaining=spores.state().targets
    for seat=1,4 do
        players[seat].unit.p=point(remaining[seat].x,remaining[seat].y)
    end
    f.t=f.t+1
    spores.after_combat()
end
local completed=spores.state()
view.update(completed)
assert(completed.phase=='success' and view.inspect().title=='目标完成 · 拾集夜孢' and view.inspect().markers==0)
local fact={round=f.r,event='EV_001',tick=f.t}
growth.on_event_success(fact) -- duplicate notification before the first batch opens
growth.activate_pending();choose_all('EV_001',2)
growth.on_event_success(fact);growth.activate_pending()
assert(not growth.paused() and #f:records('SPORE_REWARD_QUEUED')==4 and #f:records('CHOICE_APPLIED')==8)
f.t=f.t+61
view.update(spores.state())
assert(not view.inspect().visible)
f.r=f.r+1
growth.reset();spores.reset('next_round')
growth.on_event_success(fact);growth.activate_pending()
assert(not growth.paused() and #f:records('SPORE_REWARD_QUEUED')==4 and spores.state().collected==0)
print('PASS ordinary expedition windows, four local progress and compass labels, seal and spore rewards 4+4; each seat earned Familiar ranks 1 then 2, stale and duplicate messages paid zero')
