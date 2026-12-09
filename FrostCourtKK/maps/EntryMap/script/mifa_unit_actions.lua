-- Presentation follows accepted battle events. Movement, hit geometry and projectile clocks are owned by combat.
local Actions={}
local assets={
    CH_001={model=200801,source=504017,cast='ability_1',socket='right_hand_effect'},
    EN_001={model=203042,source=506058},
    EN_005={model=101479,source=101479,socket='fx_03'}, -- The model binds this socket to mouth_bone.
    BS_001={model=100786,source=100786},
}
-- Both trial roles use the same validated rig and socket until final art arrives.
assets.CH_002=assets.CH_001
assets.EN_012=assets.EN_005
function Actions.new(world)
    local api={}
    local actors,order={},{}
    local function event(a,action,clip,socket,key,resource)
        world.record('UNIT_ACTION',('kind=%s actor=%d life=%d unit=%d model=%d action=%s clip=%s socket=%s key=%s fx=%d')
            :format(a.kind,a.id,a.life,a.unit:get_id(),a.unit:get_model(),action,clip or 'none',
                socket or 'none',key or 'none',resource or 0))
    end
    function api.register(a)
        local def=assets[a.kind]
        if not def or not a.unit.get_model then return end
        local model=a.unit:get_model()
        if model~=def.model and model~=def.source then return end
        actors[a]={}
        order[#order+1]=a
        event(a,'spawn','idle1')
    end
    local function release_flash(s)
        if s.flash then s.flash:remove();s.flash=nil end
    end
    local function flash(a,s,socket,resource,scale)
        if not s.flash or s.at~=world.tick() then
            release_flash(s)
            s.flash=y3.particle.create{type=resource,target=a.unit,socket=socket,scale=scale,
                follow_scale=false,immediate=true,time=-1}
            s.at=world.tick()
        end
        return s.flash
    end
    function api.socket(a)
        return actors[a] and assets[a.kind].socket or nil
    end
    function api.hero_cast(a,spell,key,resource)
        local s=actors[a]
        if not s then return end
        local moving=a.unit:is_moving()
        local clip=moving and 'walk' or assets[a.kind].cast
        -- No upper-body layer is authored for this placeholder. While walking only the hand flashes.
        if not moving and s.last_pose~=world.tick() then
            a.unit:play_animation(clip,1,0,.32,false,true,.06,false)
            s.pose_until=world.tick()+7
            s.last_pose=world.tick()
        end
        local socket=assets[a.kind].socket
        local fx=flash(a,s,socket,resource,.32)
        if world.feedback and fx then world.feedback.projectile(fx,a.id,0) end
        event(a,moving and 'cast_moving' or 'cast_still',clip,socket,key,resource)
    end
    function api.native_clip(a,action,clip,key,resource)
        local s=actors[a]
        if not s then return end
        local socket
        if resource then
            socket=assets[a.kind].socket
            flash(a,s,socket,resource,.32)
        end
        event(a,action,clip,socket,key,resource)
    end
    function api.died(a)
        local s=actors[a]
        if not s then return end
        release_flash(s)
        s.pose_until=nil
        if a.kind=='EN_001' or assets[a.kind]==assets.EN_005 then
            -- Both native death takes exceed the one-second ordinary-enemy retirement window.
            a.unit:set_animation_speed((a.kind=='EN_001' and 1.199 or 2)/.95)
        end
        -- Boss controllers own their explicit death action.
        if not a.is_boss and a.kind~='BS_001' and a.kind~='BS_002' then event(a,'death','die',nil,a.last_key) end
    end
    function api.revive(a)
        if actors[a] then actors[a].moving=nil;event(a,'revive','idle1') end
    end
    function api.step()
        local tick=world.tick()
        for _,a in ipairs(order) do
            local s=actors[a]
            if s.flash and tick-s.at>=4 then release_flash(s) end
            if not a.locked and not a.departed and a.unit:is_exist() and a.unit:is_alive() then
                local moving=a.unit:is_moving()
                if s.pose_until and moving then
                    a.unit:stop_animation(assets[a.kind].cast)
                    event(a,'yield_walk','walk')
                end
                if s.pose_until and (moving or tick>=s.pose_until) then s.pose_until=nil end
                if s.moving~=moving then
                    if moving or s.moving then event(a,moving and 'walk' or 'idle',moving and 'walk' or 'idle1') end
                    s.moving=moving
                end
            end
        end
    end
    function api.pause(value)
        for _,a in ipairs(order) do
            local s=actors[a]
            if s.flash then s.flash:set_animation_speed(value and 0 or 1) end
        end
    end
    function api.remove(a)
        local s=actors[a]
        if not s then return end
        release_flash(s)
        actors[a]=nil
        for i,v in ipairs(order) do
            if v==a then table.remove(order,i);break end
        end
    end
    function api.clear_flashes()
        for _,a in ipairs(order) do
            local s=actors[a]
            release_flash(s)
            s.pose_until=nil
        end
    end
    return api
end
return Actions
