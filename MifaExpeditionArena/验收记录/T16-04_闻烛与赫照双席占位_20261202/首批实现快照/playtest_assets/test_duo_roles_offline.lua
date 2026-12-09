-- Two independent simulated sync endpoints, using the production camp controller.
local Roles=require 'mifa_roles'
local Build=require 'mifa_spell_build'
local active,round,phase=1,1,'prepare'
local endpoints,callbacks,messages,commits={},{},{},{}
local live={true,true}
local function viewer(id) return {get_id=function() return id end} end
y3={sync={onSync=function(name,cb) callbacks[active][name]=cb end,
    send=function(name,packet) messages[#messages+1]={name=name,packet=packet,seat=active} end},
    player={with_local=function(cb) cb(viewer(active)) end}}
for seat=1,2 do
    active=seat
    callbacks[seat]={}
    commits[seat]=0
    endpoints[seat]=Roles.new{round=function() return round end,phase=function() return phase end,
        online=function(id) return live[id] end,record=function() end,apply=function() end}
end
local function click(seat,role)
    active=seat; assert(endpoints[seat].send(seat,round,role))
    return messages[#messages]
end
local function deliver(m)
    for peer=1,2 do
        active=peer; callbacks[peer][m.name](m.packet,viewer(m.seat))
    end
end
local function start()
    local acks={}
    for peer=1,2 do
        active=peer
        assert(endpoints[peer].start(function() commits[peer]=commits[peer]+1 end))
        acks[peer]=messages[#messages]
    end
    return acks
end
local function step(n)
    for _=1,n do for peer=1,2 do active=peer; endpoints[peer].step() end end
end
local sun,orb='CH_002','CH_001'
local first=click(1,sun);local latest=click(1,orb)
deliver(latest);deliver(first);deliver(latest)
local second=click(2,sun)
local acks=start()
assert(not endpoints[2].send(2,round,orb))
deliver(acks[2]);deliver(second);step(1)
assert(commits[1]==0 and commits[2]==0)
deliver(acks[1]);step(1)
for peer=1,2 do
    assert(commits[peer]==1 and endpoints[peer].get(1)==orb and endpoints[peer].get(2)==sun)
end
phase='battle'; assert(not endpoints[1].send(1,round,sun))
round,phase=2,'prepare';deliver(first)
local same=click(1,sun);deliver(same)
assert(endpoints[2].get(1)==sun and endpoints[2].get(2)==sun)
local expired=start();deliver(expired[1]);step(100)
assert(not endpoints[1].locking() and commits[1]==1)
local retried=start();deliver(expired[2]);deliver(retried[1]);step(1)
assert(endpoints[1].locking() and commits[1]==1)
live[2]=false;step(1)
assert(commits[1]==2 and commits[2]==2 and endpoints[1].party()=='P1 赫照')
print('PASS remote ownership, same/different roles, reordered rapid clicks, start while role is in flight, late/duplicate/old packets, timeout retry, departure')

local fixture=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
for _,expanded in ipairs({false,true}) do
    local f=fixture(expanded)
    local a,b=f:hero(1,0,0),f:hero(2,1000,0)
    f.c.select_role(a.id,sun);f.c.select_role(b.id,sun)
    assert(a.build~=b.build and a.build.slots~=b.build.slots)
    assert(Build.spell_level(a.build,'SP_003')==0 and f.c.spell_stats(b).spell_id=='SP_018')
    assert(f.c.apply_upgrade(a,'SP_018'))
    local a_stats,b_stats=f.c.spell_stats(a),f.c.spell_stats(b)
    assert(math.abs(a_stats.damage-56.1)<1e-7 and b_stats.damage==51 and b_stats.radius==223)
    f.c.select_role(b.id,orb)
    local enemy1=f:enemy(140,0,1000)
    local enemy2=f:enemy(1080,0,1000)
    assert(not f.c.cast(a,enemy1))
    f.c.set_autocast(true);f:step(21)
    assert(enemy1.unit:get_hp()<1000 and enemy2.unit:get_hp()<1000)
    local pulses=f:records('AREA_PULSE','SP_018');local shots=f:records('CAST_COMMITTED','SP_003')
    assert(#pulses==1 and pulses[1].source=='1' and #shots==1 and shots[1].source=='2')
    assert(f.c.spell_stats(b).damage==10 and f.c.spell_stats(a).spell_level==2)
    local growth=require('mifa_progression').new(f.world,f.c,{pace='tuned'})
    local serial=0
    for level=2,3 do
        while growth.state().level<level do
            serial=serial+1
            local drop=assert(growth.on_enemy_death({id=100+serial,kind='EN_005',team='enemy',
                round=f.r,life=1,death_recorded=true},0,0))
            f.t=f.t+1;assert(growth.try_pickup(drop.id,1))
            for _=1,8 do f.t=f.t+1;growth.step() end
        end
        for seat,spell in ipairs({'SP_018','SP_003'}) do
            local s=growth.choice_state(seat)
            if level==3 then assert(s.choices[1].id==spell) end
            assert(growth.submit(seat,f.r,s.batch_id,s.reward_id,level==3 and spell or 'UG_007','ui'))
        end
    end
    local original=a.build
    assert(f.c.melee(enemy1,a,200,500) and a.death_recorded)
    function a.unit:reborn(p) self.p,self.hp=p,50 end
    assert(f.c.revive(a,a.unit:get_point()))
    assert(a.build==original and a.life==2 and a.role_id==sun and f.c.spell_stats(a).spell_level==3)
    assert(f.c.spell_stats(b).spell_level==2 and #a.build.slots==1 and #b.build.slots==1)
end
print('PASS default and expanded pools, independent starter cards and hits, native-wrapper revive preserves role and upgraded build')
