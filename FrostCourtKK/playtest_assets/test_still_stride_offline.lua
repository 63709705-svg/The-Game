local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Road=require 'mifa_road'
local Duo=require 'mifa_duo_stride'
local ITEM,SCROLL='RL_022','RL_016'
local function near(value,want,label)
    assert(type(value)=='number' and math.abs(value-want)<.0001,('%s: got %s, wanted %g'):format(label,tostring(value),want))
end
local function speed(hero)return hero.unit:get_attr('移动速度') end
local function pos(hero,x,y)hero.unit.p=point(x,y or 0) end
local function move(hero,dx,dy)
    local p=hero.unit:get_point()
    pos(hero,p:get_x()+dx,p:get_y()+(dy or 0))
end
local function step(f,n,callback)
    for i=1,n do
        f.t=f.t+1
        if callback then callback(i) end
        f.c.refresh_armor_edges()
        f.c.step() -- Arena pre-step and Combat's standalone fallback share the same effective tick.
    end
end
local function state(c,hero,stacks,still,moving)
    local s=c.still_stride_state(hero)
    assert(s.owned and s.stacks==stacks and s.still_ticks==still and s.moving_ticks==moving,
        ('got %s/%s/%s; want %s/%s/%s'):format(s.stacks,s.still_ticks,s.moving_ticks,stacks,still,moving))
    near(s.percent,6*stacks,'display percent')
    return s
end
local function pick_all(n,pick,owner,id)
    local receipt
    for seat=1,n do
        if seat==owner then receipt=pick(seat,id) else pick(seat,nil,ITEM) end
    end
    return receipt
end

for _,n in ipairs({1,2}) do for _,path in ipairs({'natural','scroll_bonus','extra'}) do
    local f,c,h,g,natural,extra,pick=room(n)
    local seat=n
    step(f,43)
    local wanted=path=='natural' and ITEM or SCROLL
    natural('parent',{[seat]=wanted})
    local rows=f:records('RELIC_POOL')
    local ids=rows[seat].pool
    assert(ids:find(ITEM,1,true) and (ids:find('RL_021',1,true)~=nil)==(n>1))
    f.roll='low'
    if path=='scroll_bonus' then f:choose_bonus(seat,ITEM) end
    local receipt=pick_all(n,pick,seat,wanted)
    if path~='natural' then
        local b=f:records('RELIC_SCROLL_BONUS')[1]
        assert(b.pool:find(ITEM,1,true))
    end
    if path=='extra' then
        assert(not g.has_relic(seat,ITEM));extra('parent',seat,ITEM)
        receipt=pick_all(n,pick,seat,ITEM)
    end
    local grants={}
    for _,r in ipairs(f:records('RELIC_ACQUIRED')) do if r.option==ITEM then grants[#grants+1]=r end end
    assert(#grants==1 and grants[1].reward==receipt.reward_id and grants[1].player==tostring(seat)
        and grants[1].origin==(path=='scroll_bonus' and 'scroll_bonus' or 'choice'))
    state(c,h[seat],0,0,0);step(f,19);state(c,h[seat],0,19,0)
    local accepted,why=g.submit(seat,receipt.round,receipt.batch_id,receipt.reward_id,path=='scroll_bonus' and SCROLL or ITEM,'ui',receipt.revision)
    assert(accepted and why=='already_submitted')
    step(f,1);state(c,h[seat],1,0,0);near(speed(h[seat]),212,'first stack')
    if n==2 then
        assert(not c.still_stride_state(h[1]).owned)
        near(speed(h[1]),200,'teammate')
    end
end end
print('PASS both solo and two-person ordinary/scroll-bonus/extra chest paths actually grant one owner. No credit before acquisition, replay during tick 19 does not reset the first stack at tick 20')

local f,c,h,g,natural,extra,pick=room(1)
local hero=h[1]
natural('first',{ITEM});pick(1,ITEM)
hero.unit.is_moving=function()return true end -- held against a wall, no actual displacement
step(f,99);state(c,hero,4,19,0);near(speed(hero),248,'four')
step(f,1);state(c,hero,5,0,0);near(speed(hero),260,'full')
step(f,48);state(c,hero,5,0,0)
hero.unit.is_moving=function()return false end -- external displacement without a motion order is still real
for _=1,19 do
    step(f,1,function()move(hero,0,.07) end)
    step(f,1)
end
local before=c.still_stride_state(hero)
assert(before.stacks==5 and before.moving_ticks==19)
step(f,1,function()move(hero,.07,0) end);state(c,hero,4,0,0)
step(f,19);state(c,hero,4,19,0)
step(f,1,function()move(hero,.07,0) end);state(c,hero,4,0,1)
step(f,20);state(c,hero,5,0,1)
step(f,19,function()move(hero,-.07,0) end);state(c,hero,4,0,0)
step(f,80,function()move(hero,-.07,0) end);state(c,hero,0,0,0);near(speed(hero),200,'no stacks')
step(f,37,function()move(hero,0,-.07) end);state(c,hero,0,0,0)
print('PASS held input against a wall reaches 5 at 100 ticks and cannot bank ready stacks; short moves and short stops retain movement debt, interrupt partial standing, and never accumulate negative stacks')

-- Start the quantized coordinate comparison at exactly zero.
step(f,1,function()pos(hero,0,0) end)
step(f,19,function(i)pos(hero,i%2==0 and .0004 or -.0004,0) end)
state(c,hero,0,19,0)
step(f,1,function()pos(hero,.001,0) end);state(c,hero,0,0,0)
step(f,20);state(c,hero,1,0,0)
step(f,7,function()move(hero,.1,0) end);state(c,hero,1,0,7)
c.set_paused(true)
for _=1,37 do f.t=f.t+1;move(hero,1,0);c.refresh_armor_edges();c.step() end
state(c,hero,1,0,7)
c.set_paused(false);step(f,1);state(c,hero,1,1,7)
step(f,13,function()move(hero,1,0) end);state(c,hero,0,0,0)
step(f,40);state(c,hero,2,0,0)
c.set_ghost(hero,true);near(speed(hero),200,'ghost releases bonus')
step(f,50);assert(c.still_stride_state(hero).stacks==0)
c.set_ghost(hero,false);c.refresh_armor_edge(hero);step(f,20);state(c,hero,1,0,0)
local killer=f:enemy(hero.unit.p:get_x()+10,hero.unit.p:get_y(),1000)
assert(c.melee(killer,hero,1000,100))
near(speed(hero),200,'actual death clears bonus');assert(c.still_stride_state(hero).stacks==0)
function hero.unit:reborn(p) self.hp=100;self.p=p end
assert(c.revive(hero,point(0,0)));c.refresh_armor_edge(hero);step(f,20);state(c,hero,1,0,0)
assert(c.leave_seat(1,'native_leave'));g.leave_seat(1);near(speed(hero),200,'departure')
g.finish_round();c.finish_round();f.r=2;g.reset();c.clear('reset')
local fresh=f:hero(1,0,0);fresh.unit:set_attr('移动速度',200,'基础');step(f,100)
assert(not g.has_relic(1,ITEM) and not c.still_stride_state(fresh).owned)
near(speed(fresh),200,'new run');near(c.still_stride_state(hero).stacks,0,'retired actor')
print('PASS 0.001cm quantized coordinate boundary, frozen motion while paused, continued consumption without charging paused distance, actual death and revive, ghost, disconnect, fresh round')

f,c,h,g,natural,extra,pick=room(1)
hero=h[1];natural('settlement',{ITEM});pick(1,ITEM)
step(f,30);state(c,hero,1,10,0)
c.set_paused(true);step(f,25,function()move(hero,1,0) end)
state(c,hero,1,10,0)
c.set_paused(false);step(f,10);state(c,hero,2,0,0)
step(f,9,function()move(hero,1,0) end);step(f,4);state(c,hero,2,4,9)
pos(hero,800,500);c.reanchor_still_stride(hero);state(c,hero,2,4,9)
step(f,16);state(c,hero,3,0,9)
near(speed(hero),236,'active stack before settlement')
c.finish_round();g.finish_round()
near(speed(hero),200,'settlement revokes the active effect')
assert(c.still_stride_state(hero).stacks==0)
print('PASS choice pause preserves a partial stand timer, encounter teleport keeps both counters, settlement immediately removes the live three-stack bonus')

-- Acquire the three interacting relics via actual personal chest submissions.
f,c,h,g,natural,extra,pick=room(2)
natural('pair',{ITEM,'RL_017'});pick(1,ITEM);pick(2,'RL_017')
natural('armor',{'RL_019','RL_014'});pick(1,'RL_019');pick(2,'RL_014')
hero=h[1]
assert(c.apply_upgrade(hero,'UG_005',1) and c.apply_upgrade(hero,'UG_003',1))
local road,duo=Road.new(f.world,c),Duo.new(f.world,c)
local function noop() end
y3.ctimer={loop=noop};y3.config={sync={}};y3.point={create=point};y3.sync={onSync=noop}
local movement=require('mifa_movement').new{hero=function(seat)return h[seat].unit end,test=true,mode=function()return 'manual' end,
    roster=function()return {1,2} end,round=f.world.round,tick=f.world.tick,record=f.world.record}
for seat,actor in ipairs(h) do
    actor.player.get_id=function()return seat end
    actor.unit.get_id=function()return seat end
    function actor.unit:move_to_pos(p)self.order=p end
    function actor.unit:stop()self.order=nil end
end
local function lane()
    for x=-3600,3300,100 do for y=-3600,3600,100 do
        local ok=true
        for dx=0,620,20 do if not Road.contains(x+dx,y) then ok=false;break end end
        if ok then return x,y end
    end end
    error('no continuous road lane for 20-tick measurement')
end
local x,y=lane()
pos(hero,x,y);pos(h[2],x+121,y)
local function combined_step()
    f.t=f.t+1;road.step();c.refresh_armor_edges();duo.step();movement.step();c.step()
end
combined_step()
for _=1,100 do combined_step() end
state(c,hero,5,0,0)
local baseline=216+50
local armor_factor=.96
near(speed(hero),baseline*1.30*armor_factor,'road haste still armor')
pos(h[2],x+115,y);combined_step();state(c,hero,5,0,0)
local walking_speed=baseline*1.30*armor_factor*1.25
near(speed(hero),walking_speed,'road haste still armor duo')
hero.unit:add_attr('移动速度',-20,'增益')
for _=1,4 do combined_step();near(speed(hero),(baseline-20)*1.30*armor_factor*1.25,'slow layer') end
hero.unit:add_attr('移动速度',20,'增益');combined_step()
near(speed(hero),walking_speed,'slow removed')
movement.apply_intent(hero.player,{round=f.r,seq=1,mask=8,heading=0,source='injected'})
-- Advance the native unit stand-in toward the exact target ordered by the actual WASD driver.
for i=1,20 do
    combined_step()
    near(speed(hero),walking_speed,'first 20 movement layers')
    local px=math.min(assert(hero.unit.order):get_x(),hero.unit.p:get_x()+speed(hero)/20)
    pos(hero,px,y);pos(h[2],px+115,y)
end
local distance=hero.unit.p:get_x()-x
near(distance,walking_speed,'actual twenty-tick lane displacement')
combined_step();state(c,hero,4,0,0)
near(speed(hero),baseline*1.24*armor_factor*1.25,'first layer consumed')
movement.apply_intent(hero.player,{round=f.r,seq=2,mask=0,heading=0,source='injected'})
assert(not hero.unit.order)
hero.build.relics[ITEM]=nil;combined_step()
near(speed(hero),baseline*armor_factor*1.25,'022 release preserves road, haste, 019 and 017')
hero.build.relics.RL_019=nil;combined_step();near(speed(hero),baseline*1.25,'019 release')
duo.clear('round_ended');near(speed(hero),baseline,'017 release')
road.release(hero,'round_ended');near(speed(hero),216,'road release only')
print(('PASS production WASD 20-tick lane: zero-stack ground baseline=216, road=266, five stacks x1.30, 16 armor x0.96, partner x1.25 gives %.3f cm; after 20 sampled moves: %.3f, removal restores 319.200/332.500/266/216 without stealing layers'):format(distance,baseline*1.24*armor_factor*1.25))
