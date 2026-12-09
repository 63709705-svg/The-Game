-- The crawler AI, combat damage, windup and target selection are production code.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Enemy=require 'mifa_enemy'
local roles={'CH_001','CH_002','CH_001','CH_002'}
local function noop() end
local function nav_point(x,y)
    local p=point(x,y)
    function p:get_angle_with(q) return math.deg(math.atan(q:get_y()-y,q:get_x()-x)) end
    return p
end
arg.lua_mifa_legacy_enemy_models='yes'
GameAPI={
    get_random_int=function(lo,hi) assert(lo==1 and hi==100);return 100 end,
    create_unit_command_customized_move_to_pos=function(dest,static,dynamic)
        assert(static and not dynamic)
        return {point=dest,closing=true}
    end,
}
y3.player.get_by_id=function(id) assert(id==31);return {} end
y3.game.set_object_color=noop

local function room(dist,nav_radius,rocks)
    local f=fixture(false,4000,rocks)
    local c,w=f.c,f.world
    w.point=nav_point
    w.layout.regions={spawn={x=3000,y=3000,radius=20}}
    w.heroes,w.alive,w.targetable,w.register_enemy,w.melee=c.heroes,c.alive,c.targetable,c.register_enemy,c.melee
    local actors,mobs={},{}
    local next_unit_id=100
    y3.unit={create_unit=function(_,_,p)
        local u=unit(p:get_x(),p:get_y())
        next_unit_id=next_unit_id+1
        u.native_id=next_unit_id
        u.get_id=function(self) return self.native_id end
        u.p=p
        u.set_point=function(self,dest) self.p=dest end
        u.replace_model,u.set_name,u.set_blood_bar_type,u.set_name_show_type,u.set_alert_range=noop,noop,noop,noop,noop
        u.play_animation,u.set_facing,u.set_animation_speed=noop,noop,noop
        u.add_state=function(self,id) self.flags[id]=true end
        u.get_model=function() return 203042 end
        u.get_collision_radius=function() return nav_radius end
        u.move_to_pos=function(self,dest) self.order={point=dest};self.normal_orders=(self.normal_orders or 0)+1 end
        u.command=function(self,order) self.order=order;self.short_orders=(self.short_orders or 0)+1 end
        u.stop=function(self) self.order=nil end
        u.is_moving=function(self) return self.order~=nil end
        return u
    end}
    for seat,role in ipairs(roles) do
        actors[seat]=f:hero(seat,dist,seat*600-1500)
        actors[seat].unit.get_collision_radius=function() return nav_radius end
        c.select_role(seat,role)
    end
    local ai=Enemy.new(w)
    ai.set_spawning(false)
    for seat=1,4 do
        mobs[seat]=assert(ai.spawn(0,seat*600-1500,{kind='EN_001',fixture=true,pack_slot=1}))
    end
    local function advance(n,navigate)
        for _=1,n do
            f.t=f.t+1
            if navigate then
                for seat,mob in ipairs(mobs) do
                    local u=mob.unit
                    if u.order then
                        local x,y=u.p:get_x(),u.p:get_y()
                        local goal=u.order.point:get_x()
                        -- Model normal unit avoidance at the sum of the two navigation radii.
                        if not u.order.closing then goal=math.min(goal,actors[seat].unit.p:get_x()-2*nav_radius) end
                        u.p=nav_point(math.max(x,math.min(x+165/20,goal)),y)
                    end
                end
            end
            ai.step(f.t)
        end
    end
    return f,actors,mobs,advance,ai
end

if ...=='fixtures_only' then return room end

for _,distance in ipairs({97.5,97.51,98,100,110,111}) do
    local f,party,mobs,advance=room(distance,50)
    advance(14)
    for _,h in ipairs(party) do assert(h.unit:get_hp()==100) end
    advance(1)
    local losses={}
    for seat,h in ipairs(party) do
        local reach=roles[seat]=='CH_002' and 97.5 or 110
        local hit=distance<=reach
        assert(h.unit:get_hp()==(hit and 94 or 100))
        losses[seat]=100-h.unit:get_hp()
        local count=0
        for _,row in ipairs(f:records('ENEMY_MELEE')) do
            if tonumber(row.enemy)==mobs[seat].id then
                assert(tonumber(row.player)==seat and tonumber(row.reach_cm)==reach and row.tick==15)
                count=count+1
            end
        end
        assert(count==(hit and 1 or 0))
    end
    print(('EDGE distance=%.2f loss_by_seat=%d/%d/%d/%d'):format(distance,table.unpack(losses)))
end

local f,party,mobs,advance=room(97.5,50)
advance(5)
assert(#f:records('ENEMY_MELEE_WINDUP')==4)
party[2].unit.p=point(98,party[2].unit.p:get_y())
party[3].unit.p=point(111,party[3].unit.p:get_y())
advance(10)
assert(party[1].unit:get_hp()==94 and party[2].unit:get_hp()==100 and party[3].unit:get_hp()==100 and party[4].unit:get_hp()==94)
assert(#f:records('ENEMY_MELEE_MISS')==2 and #f:records('ENEMY_MELEE')==2)
advance(39)
assert(party[1].unit:get_hp()==94 and party[4].unit:get_hp()==94)
advance(1)
assert(party[1].unit:get_hp()==88 and party[4].unit:get_hp()==88)
print('PASS four real windups, retreat during windup cancels contact separately; repeat strikes 40 ticks apart')

for _,radius in ipairs({50,70}) do
    f,party,mobs,advance=room(230,radius)
    advance(65,true)
    for _,seat in ipairs({2,4}) do
        local u=mobs[seat].unit
        assert(u.normal_orders>0 and u.short_orders>0 and party[seat].unit:get_hp()<100)
        local separation=party[seat].unit.p:get_x()-u.p:get_x()
        assert(separation>=87.49 and separation<=97.501)
    end
    assert(not mobs[1].unit.short_orders and not mobs[3].unit.short_orders)
    print(('PASS final approach ignores dynamic avoidance only at He, navigation radii %d+%d, normal AI reaches and hits'):format(radius,radius))
end
f,party,mobs,advance=room(99,50,{{x=85,y=-300,radius=5}})
advance(15)
assert(not mobs[2].unit.short_orders and party[2].unit:get_hp()==100)
print('PASS normal chase retained across an intervening rock')
