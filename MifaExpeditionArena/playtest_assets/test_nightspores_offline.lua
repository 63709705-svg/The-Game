-- Uses the MP_001 layout, production event and combat eligibility; only Y3 units, effects and navigation are local.
local fixture,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Layout=require 'mifa_map_layout'
local Spores=require 'mifa_nightspores'
local function game(config)
    local f=fixture(false,6400)
    f.world.layout=Layout
    for seat=1,4 do f:hero(seat,0,0) end
    f.rewards={}
    f.world.on_nightspores_success=function(fact)
        assert(fact.event=='EV_001' and fact.tick==f.t and fact.round==f.r and fact.collected==fact.total)
        f.rewards[#f.rewards+1]=fact
    end
    f.world.choice_paused=function() return f.paused==true end
    local e=Spores.new(f.world,f.c,config)
    local function step(t)
        f.t=t
        e.before_combat()
        e.after_combat()
    end
    return f,e,step
end
local function place(f,seat,m,offset)
    f.c.hero(seat).unit.p=point(m.x+(offset or 0),m.y)
end
local function handles(e)
    local all={}
    for _,m in ipairs(e.state().targets) do
        assert(m.effect.alive and m.effect.options.time==-1)
        all[#all+1]=m.effect
    end
    return all
end
local function gone(all) for _,fx in ipairs(all) do assert(not fx.alive) end end

local f,e,step=game()
step(1);step(5999)
assert(e.state().phase=='waiting' and e.state().participants==4)
step(6000)
local s=e.state()
assert(s.phase=='active' and s.total==16 and #s.targets==16 and s.remaining==16 and s.deadline==7800)
local fx=handles(e)
local function current() return e.state().targets end
local first=current()[1]
for seat=1,4 do place(f,seat,first,80.01) end
step(6001);assert(e.state().collected==0)
for seat=1,4 do place(f,seat,first,80) end
step(6002);step(6002)
local picked=f:records('SPORE_PICKUP')
assert(e.state().collected==1 and #picked==1 and picked[1].player=='1' and picked[1].slot=='1')
assert(not fx[1].alive)
for seat=1,4 do place(f,seat,current()[seat]) end
f.paused=true;step(6002);assert(e.state().collected==1 and e.state().deadline==7800)
f.paused=false;step(6003)
assert(e.state().collected==5 and #current()==11)
picked=f:records('SPORE_PICKUP')
for seat=1,4 do assert(tonumber(picked[seat+1].player)==seat) end
for tick=6004,6005 do
    for seat=1,4 do place(f,seat,current()[seat]) end
    step(tick)
end
assert(e.state().collected==13)
for seat=1,3 do place(f,seat,current()[seat]) end
step(7800);step(7800);step(7801)
assert(e.state().phase=='success' and e.state().collected==16 and e.state().ended==7800)
assert(#current()==0 and #f.rewards==1 and #f:records('SPORE_END')==1)
gone(fx)
print('PASS 4 seats / 16 spore markers on MP_001; radius 80.00 vs 80.01, shared progress 0->1->5->16, one success at tick 7800')

-- Reject invalid primary sites before considering reserves. The remaining east site is reachable by the second hero only.
local west,east=Layout.regions.event_west,Layout.regions.event_east
local blocked={x=1000,y=-800}
local invalid={{x=9000,y=0},Layout.obstacles[1],Layout.regions.boss,blocked}
local sites={invalid[1],invalid[2],invalid[3],invalid[4],west,west,east}
f,e,step=game{candidates=sites,start_tick=2,deadline=6}
for id=1,4 do
    f.c.hero(id).unit.can_walk_to=function(_,_,to)
        return to:get_x()~=blocked.x and (to:get_x()~=east.x or id==2)
    end
end
step(1)
assert(f.c.leave_seat(4,'native_disconnect'))
step(2)
s=e.state()
assert(s.participants==4 and s.total==2 and #s.targets==2)
local reduced=f:records('SPORE_TARGET_REDUCED')
assert(#reduced==1 and reduced[1].requested=='16' and reduced[1].reachable=='2')
local reasons={}
for _,r in ipairs(f:records('SPORE_SITE_REJECT')) do reasons[r.reason]=true end
for _,reason in ipairs({'boundary','obstacle','boss','spacing','navigation'}) do assert(reasons[reason],reason) end
fx=handles(e)
assert(f.c.set_ghost(f.c.hero(3),true))
place(f,3,west);place(f,4,east)
step(3);assert(e.state().collected==0)
place(f,1,west,20);place(f,2,west,10)
step(4)
assert(e.state().collected==1 and f:records('SPORE_PICKUP')[1].player=='2')
step(6)
assert(e.state().phase=='timeout' and e.state().ended==6 and e.state().remaining==1)
place(f,1,east);step(7)
assert(#f:records('SPORE_END')==1 and #f.rewards==0)
gone(fx)
print('PASS reserve sites / reduced goal 16->2; ghost and departed seat collect 0; closest living hero wins; timeout once, no reward')

f,e,step=game{candidates={invalid[1]},start_tick=1,deadline=5}
step(1)
assert(e.state().phase=='insufficient_sites' and e.state().total==0 and #f.rewards==0)
assert(#f:records('SPORE_TARGET_REDUCED')==1 and #f:records('SPORE_END')==1)
f,e,step=game{start_tick=1,deadline=5}
for _,reason in ipairs({'round_ended','exit','boss'}) do
    e.reset('start',4)
    step(1);fx=handles(e)
    local marker=e.state().targets[1]
    place(f,1,marker);step(2);assert(e.state().collected==1)
    e.clear(reason);step(3);e.clear(reason)
    assert(e.state().phase=='cleared' and e.state().collected==0 and e.state().total==0)
    assert(#e.state().targets==0 and #f.rewards==0)
    gone(fx)
    f.c.clear('restart')
    f.r=f.r+1
    for seat=1,4 do f:hero(seat,0,0) end
end
assert(#f:records('SPORE_END')==3)
e.reset('new_round',2);step(1)
assert(e.state().collected==0 and e.state().total==8)
fx=handles(e);e.reset('restart',4);gone(fx)
assert(e.state().phase=='waiting' and e.state().collected==0 and e.state().total==0 and #e.state().targets==0)
print('PASS zero reachable sites never grants success; end/exit/boss/restart release all effects; next two-seat round starts 0/8')
