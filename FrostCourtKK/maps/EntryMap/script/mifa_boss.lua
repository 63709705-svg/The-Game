-- BS_001 D-prototype settings. HP is fixed at arrival; native damage drives phase changes.
local Boss={}
local RULE={name='囊腹吞母',model=101479,template=201339863,base_hp=2100,seat_hp=1380,speed=175,scale=2.15,
    radius=90,hold_distance=640,fire_distance=1080,intro=20,transition=18,return_ticks=24}
local clips={idle='idle1',walk='walk',barrage='attack1',tracking='ability_20001',tongue='attack1',whirl='attack1',phase='hit',death='die'}
-- Authored takelengths (seconds), adjusted to the production warning and corpse windows.
local anim_rate={barrage=1.066/(28/20),tracking=2.2/(36/20),phase=.866/(16/20),death=3.166/(23/20)}
local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
function Boss.new(world,combat)
    local api={}
    local attacks=require('mifa_brood_attacks').new(world,combat)
    api.prepare_intro=attacks.prepare_intro
    local view=require('mifa_boss_view').new(world)
    local actor,phase,hp,max_hp
    local crossed,defeated,paused={},false,false
    local until_tick,hold,walking,return_at,approach=0,0,false,nil,nil
    local function animate(action)
        if not actor or not actor.unit:is_exist() or (defeated and action~='death') then return end
        local clip=assert(clips[action])
        local loop=action=='walk' or action=='idle'
        local rate=anim_rate[action] or 1
        actor.unit:play_animation(clip,rate,0,-1,loop,not loop and action~='death',.08,action=='death')
        if world.actions then world.actions.native_clip(actor,'boss_'..action,clip,action=='death' and actor.last_key or nil) end
        world.record('BOSS_ANIM',('target=%d phase=%d action=%s clip=%s model=%d rate=%.4f')
            :format(actor.id,phase,action,clip,actor.unit:get_model(),rate))
    end
    world.boss_action=function(action)
        if not actor or defeated or paused or not combat.alive(actor)
            or not clips[action] then return end
        actor.unit:stop()
        walking=false
        hold=world.tick()+1
        for _,warning in ipairs(attacks.state().warnings) do hold=math.max(hold,warning.fire_at+1) end
        animate(action)
    end
    local function render()
        if actor then view.update(phase,hp,max_hp,not defeated and world.tick()<until_tick,defeated,return_at~=nil,RULE.name) end
    end
    local function health(target,actual,key)
        if actor~=target or defeated then return end
        hp=actual
        local to=actual<=max_hp*.35 and 3 or actual<=max_hp*.70 and 2 or 1
        if to>phase then
            local prior=phase
            -- Close unfired warnings before entering the one visual transition.
            attacks.change_phase(to)
            for threshold=prior+1,to do
                local value=threshold==2 and 70 or 35
                crossed[value]=true
                world.record('BOSS_THRESHOLD',('target=%d threshold=%d from=%d to=%d hp=%.2f max_hp=%d key=%s')
                    :format(actor.id,value,prior,to,hp,max_hp,key))
            end
            phase,until_tick,hold=to,world.tick()+RULE.transition,0
            actor.unit:stop()
            walking=false
            animate('phase')
            world.record('BOSS_PHASE',('target=%d from=%d to=%d hp=%.2f max_hp=%d until_tick=%d key=%s')
                :format(actor.id,prior,phase,hp,max_hp,until_tick,key))
        end
        render()
    end
    world.boss_hp_changed=health
    world.boss_died=function(target)
        if target~=actor or defeated then return end
        hp,defeated,walking,return_at=0,true,false,nil
        attacks.clear('boss_dead')
        animate('death')
        world.record('BOSS_DEATH',('target=%d phase=%d key=%s source=%d hp=0 max_hp=%d model=%d')
            :format(target.id,phase,target.last_key or 'native',target.last_source or 0,max_hp,RULE.model))
        render()
        if world.on_boss_defeated then world.on_boss_defeated(target) end
    end
    local function nearest()
        return combat.nearest(actor,combat.heroes(),math.huge)
    end
    local function safe(x,y)
        if not world.layout.contains(x,y,RULE.radius) then return false end
        for _,r in ipairs(world.layout.obstacles) do
            if (r.x-x)^2+(r.y-y)^2<(r.radius+RULE.radius+world.layout.obstacle_nav_padding)^2 then return false end
        end
        return true
    end
    local function return_point(hero)
        local x,y=pos(hero)
        local bx,by=pos(actor)
        local angle=math.atan(by-y,bx-x)
        for i=0,15 do
            local a=angle+i*math.pi/8
            local px,py=x+860*math.cos(a),y+860*math.sin(a)
            local p=world.point(px,py)
            local open=safe(px,py)
            if open then
                for id=1,4 do
                    local other=combat.hero(id)
                    if combat.alive(other) then
                        local ox,oy=pos(other)
                        if (px-ox)^2+(py-oy)^2<250^2 then open=false;break end
                    end
                end
            end
            if open and hero.unit:can_walk_to(hero.unit:get_point(),p) then return p end
        end
    end
    local function motion(hero,tick)
        if not hero then
            if walking then actor.unit:stop();walking=false;animate('idle') end
            approach,return_at=nil,nil
            return false
        end
        local x,y=pos(actor)
        local tx,ty=pos(hero)
        local d=math.sqrt((tx-x)^2+(ty-y)^2)
        if d<=RULE.hold_distance then
            if walking then actor.unit:stop();walking=false;animate('idle') end
            approach,return_at=nil,nil
            return true
        end
        if return_at then
            if tick>=return_at then
                local p=return_point(hero)
                if p then
                    actor.unit:set_point(p,false)
                    local ax,ay=pos(actor)
                    world.record('BOSS_RETURN',('target=%d player=%d x=%.2f y=%.2f from_x=%.2f from_y=%.2f')
                        :format(actor.id,hero.id,ax,ay,x,y))
                end
                approach,return_at=nil,nil
            end
            return false
        end
        if not approach or approach.hero~=hero or tick-approach.tick>=80 then
            local stuck=approach and approach.hero==hero and (x-approach.x)^2+(y-approach.y)^2<60^2
            if not world.layout.contains(x,y,RULE.radius) or d>3200 or (stuck and d>RULE.fire_distance) then
                actor.unit:stop()
                walking=false
                return_at=tick+RULE.return_ticks
                world.record('BOSS_RETURN_WARN',('target=%d player=%d due=%d distance=%.2f'):format(actor.id,hero.id,return_at,d))
                return false
            end
            approach={hero=hero,tick=tick,x=x,y=y}
        end
        if not walking or tick%8==0 then
            if not walking then
                animate('walk')
                world.record('BOSS_CHASE',('target=%d player=%d distance=%.2f speed=%.2f')
                    :format(actor.id,hero.id,d,actor.unit:get_attr('移动速度')))
            end
            actor.unit:move_to_pos(world.point(tx,ty))
            walking=true
        end
        return d<=RULE.fire_distance
    end
    function api.start()
        if actor then return actor end
        local kind='BS_002'
        local seats=0
        for id=1,4 do
            local h=combat.hero(id)
            if h and not h.departed and h.player:is_alive() then seats=seats+1 end
        end
        assert(seats>0,'boss requires participants')
        local region=world.layout.regions.boss
        assert(safe(region.x,region.y),'boss arena centre blocked')
        local u=assert(y3.unit.create_unit(y3.player.get_by_id(31),RULE.template,world.point(region.x,region.y),180))
        u:replace_model(RULE.model)
        u:set_scale(RULE.scale)
        u:set_name(RULE.name)
        u:set_name_show_type('单位名')
        u:set_blood_bar_type(65537)
        u:set_alert_range(0)
        u:add_state('禁止普攻')
        u:add_state('禁止施法')
        u:set_attr('移动速度',RULE.speed)
        max_hp=RULE.base_hp+(seats-1)*RULE.seat_hp
        actor=combat.register_boss(u,max_hp,kind)
        actor.base_move_speed=u:get_attr('移动速度')
        actor.body_radius=RULE.radius
        u:set_collision_radius(RULE.radius)
        phase,hp,until_tick=1,u:get_hp(),world.tick()+RULE.intro
        crossed,defeated,paused={},false,false
        hold,walking,approach,return_at=0,false,nil,nil
        attacks.start(actor,phase)
        local x,y=pos(actor)
        world.record('BOSS_SPAWN',('target=%d kind=%s phase=1 model=%d unit=%d hp=%.2f max_hp=%d seats=%d x=%.2f y=%.2f scale=%.2f')
            :format(actor.id,kind,u:get_model(),u:get_id(),hp,max_hp,seats,x,y,RULE.scale))
        animate('idle')
        render()
        return actor
    end
    function api.step()
        if not actor or defeated or paused or not combat.alive(actor) then return end
        local current=actor.unit:get_hp()
        if current~=hp then health(actor,current,'native') end
        local tick=world.tick()
        local allow=false
        if tick>=until_tick and tick>=hold then allow=motion(nearest(),tick) end
        attacks.step(tick,allow)
        render()
    end
    function api.set_paused(value)
        if not actor or defeated or paused==value then return end
        paused=value
        attacks.set_paused(value)
        if value then
            actor.unit:stop()
            actor.unit:add_state('动画定帧')
            walking=false
        else actor.unit:remove_state('动画定帧') end
    end
    function api.clear(reason)
        attacks.clear(reason or 'clear')
        if actor then combat.remove(actor,reason or 'clear') end
        actor,phase,hp,max_hp=nil,0,0,0
        crossed,defeated,paused={},false,false
        hold,walking,approach,return_at,until_tick=0,false,nil,nil,0
        view.clear()
    end
    function api.state()
        return {active=actor~=nil and not defeated,defeated=defeated,phase=phase or 0,hp=hp or 0,max_hp=max_hp or 0,
            actor=actor,threshold70=crossed[70] or false,threshold35=crossed[35] or false,
            transition_until=until_tick,attacks=attacks.state(),paused=paused}
    end
    api.inspect=view.inspect
    return api
end
return Boss
