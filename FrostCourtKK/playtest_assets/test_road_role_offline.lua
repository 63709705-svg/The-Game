-- Movement sends the native move orders. The offline unit advances on an unobstructed lane at 20 Hz.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Road=require 'mifa_road'
local Movement=require 'mifa_movement'
local f=fixture(false)
local seats={1,2,3,4}
local heroes={}
local function noop() end
local function near(a,b) assert(math.abs(a-b)<.000001,('got %.4f, expected %.4f'):format(a,b)) end
local viewer=1
local label={set_anchor=noop,set_ui_size=noop,set_font_size=noop,set_text_alignment=noop,
    set_text_color=noop,set_intercepts_operations=noop,set_absolute_pos=noop}
function label:set_visible(visible) self.visible=visible end
function label:is_visible() return self.visible end
function label:set_text(text) self.text=text end
y3.ui={get_window_width=function() return 1600 end,get_window_height=function() return 900 end,
    get_ui=function() return {create_child=function() return label end} end}
y3.player.with_local=function(fn) fn(heroes[viewer].player) end
y3.ctimer={loop=noop}
y3.config={sync={}}
y3.point={create=point}
y3.sync={onSync=noop}
GameAPI={get_ui_resolution_y=function() return 900 end}

local road_y={400,450,-350,-400}
local swap_y={-350,-400,400,450}
for _,seat in ipairs(seats) do
    local hero=f:hero(seat,1000,road_y[seat])
    heroes[seat]=hero
    hero.player.get_id=function() return seat end
    hero.unit.get_id=hero.player.get_id
    hero.unit:set_attr('移动速度',200,'基础')
    f.c.select_role(seat,seat%2==0 and 'CH_002' or 'CH_001')
    function hero.unit:move_to_pos(target) self.order=target end
    function hero.unit:stop() self.order=nil end
end
local road=Road.new(f.world,f.c)
local movement=Movement.new{hero=function(seat) return heroes[seat].unit end,
    test=true,mode=function() return 'manual' end,roster=function() return seats end,
    round=f.world.round,tick=f.world.tick,record=f.world.record}
local function check_seat(seat,phase,speed,hud)
    viewer=seat
    road.step()
    local s=road.state(seat)
    assert(s.phase==phase and s.base==200)
    near(s.speed,speed)
    local ui=road.inspect()
    assert(ui.visible==(hud~=nil) and ui.text==(hud or ''),'wrong local HUD at seat '..seat)
    if hud then assert(label.text==hud) end
end
local function input(seq,mask)
    for _,hero in ipairs(heroes) do
        movement.apply_intent(hero.player,{round=f.r,seq=seq,mask=mask,heading=0,source='injected'})
    end
end
local function walk_second(seq,expected)
    local start={}
    for seat,hero in ipairs(heroes) do start[seat]=hero.unit.p:get_x() end
    input(seq,8)
    for _=1,20 do
        f.t=f.t+1
        road.step()
        movement.step()
        for _,hero in ipairs(heroes) do
            local u=hero.unit
            local goal=assert(u.order,'missing movement order')
            near(goal:get_y(),u.p:get_y())
            assert(goal:get_x()>u.p:get_x())
            u.p=point(math.min(goal:get_x(),u.p:get_x()+u:get_attr('移动速度')/20),u.p:get_y())
        end
    end
    input(seq+1,0)
    local distances={}
    for seat,hero in ipairs(heroes) do
        assert(not hero.unit.order)
        distances[seat]=hero.unit.p:get_x()-start[seat]
        near(distances[seat],expected[seat])
    end
    print(('MEASURE one_second_displacement_cm=%.0f/%.0f/%.0f/%.0f'):format(table.unpack(distances)))
end

check_seat(1,'road',250,'石道加速  +25%')
check_seat(2,'road',264,'石道加速  +32%')
check_seat(3,'off',200)
check_seat(4,'off',200)
walk_second(1,{250,264,200,200})

for seat,hero in ipairs(heroes) do hero.unit.p=point(1000,swap_y[seat]) end
f.t=f.t+1
check_seat(1,'linger',250,'石道余速  +25%  ·  1.0秒')
check_seat(2,'linger',264,'石道余速  +32%  ·  1.0秒')
check_seat(3,'road',250,'石道加速  +25%')
check_seat(4,'road',264,'石道加速  +32%')
local expiry=road.state(2).expires
assert(expiry==f.t+20 and road.state(1).expires==expiry)
for _=1,19 do f.t=f.t+1; road.step() end
check_seat(1,'linger',250,'石道余速  +25%  ·  0.1秒')
check_seat(2,'linger',264,'石道余速  +32%  ·  0.1秒')
f.t=f.t+1
check_seat(1,'off',200)
check_seat(2,'off',200)
walk_second(3,{200,200,250,264})

local actor=heroes[4]
actor.unit:add_attr('移动速度',-30,'增益')
actor.unit.p=point(1000,-400)
f.t=f.t+1
check_seat(4,'linger',234,'石道余速  +32%  ·  1.0秒')
actor.unit.p=point(1000,450)
f.t=f.t+1
check_seat(4,'road',234,'石道加速  +32%')
assert(road.state(4).expires==0)
actor.unit:set_hp(0)
f.t=f.t+1
check_seat(4,'off',170)
check_seat(3,'road',250,'石道加速  +25%')
actor.unit:set_hp(100)
actor.unit.p=point(1000,-400)
check_seat(4,'off',170)
actor.unit.p=point(1000,450)
check_seat(4,'road',234,'石道加速  +32%')
road.clear('round_reset')
for seat,hero in ipairs(heroes) do
    assert(road.state(seat).phase=='off')
    near(hero.unit:get_attr('移动速度'),seat==4 and 170 or 200)
end
assert(not road.inspect().visible)
f.c.select_role(4,'CH_001')
f.t=f.t+1
check_seat(4,'road',220,'石道加速  +25%')
check_seat(3,'road',250,'石道加速  +25%')
print('PASS four local HUDs, 20-tick linger, reentry without stacking, inactive unit, round reset and independent slow')
