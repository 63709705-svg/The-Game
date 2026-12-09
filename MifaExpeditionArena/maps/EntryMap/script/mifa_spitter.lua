-- The spitter and rooted flower use one telegraph and projectile simulation.
local Spitter = {}
Spitter.style = {name='蚀液喷兽', model=101479, hp=40, speed=155}
Spitter.styles={EN_005=Spitter.style,EN_012={name='裂隙花卫',model=101479,hp=40,speed=0}}
local RANGE, WINDUP, RECOVERY = 760, 20, 45
local GROUP_WINDUP,GROUP_SPACING=30,35
local SPEED, LIFETIME, HIT_RADIUS, DAMAGE = 24, 56, 48, 8
local PROJECTILE_RADIUS = 12
local ARROW_FX, ACID_FX = 101743, 101176

local function position(actor)
    local p = actor.unit:get_point()
    return p:get_x(), p:get_y()
end

-- First intersection along a finite displacement, in [0, 1]. Start-inside also collides.
local function first_circle(x, y, vx, vy, cx, cy, r)
    local ox, oy = x-cx, y-cy
    local c = ox*ox+oy*oy-r*r
    if c <= 0 then return 0 end
    local a, b = vx*vx+vy*vy, ox*vx+oy*vy
    if a == 0 or b >= 0 then return nil end
    local disc = b*b-a*c
    if disc < 0 then return nil end
    local t = (-b-math.sqrt(disc))/a
    if t <= 1 then return t end
end

-- Entry and exit fractions of the ray on one axis of a wall rectangle.
local function slab(origin, delta, lo, hi)
    if delta==0 then
        if origin<lo or origin>hi then return math.huge,-math.huge end
        return -math.huge,math.huge
    end
    local a,b=(lo-origin)/delta,(hi-origin)/delta
    return math.min(a,b),math.max(a,b)
end

local function first_terrain(layout, x, y, vx, vy, body_radius, rock_padding)
    body_radius=body_radius or PROJECTILE_RADIUS
    local t, reason = math.huge, nil
    local function limit(value, why)
        if value and value >= 0 and value <= 1 and value < t then t,reason=value,why end
    end
    if not layout.contains(x,y,body_radius) then return 0,'wall' end
    local pad=layout.wall_thickness/2+body_radius
    local a=layout.boundary[#layout.boundary]
    for _,b in ipairs(layout.boundary) do
        local x0,x1=slab(x,vx,math.min(a[1],b[1])-pad,math.max(a[1],b[1])+pad)
        local y0,y1=slab(y,vy,math.min(a[2],b[2])-pad,math.max(a[2],b[2])+pad)
        local entry=math.max(x0,y0)
        if entry<=math.min(x1,y1) then limit(entry,'wall') end
        a=b
    end
    for _, rock in ipairs(layout.obstacles) do
        limit(first_circle(x,y,vx,vy,rock.x,rock.y,rock.radius+body_radius+(rock_padding or 0)), 'rock')
    end
    return t, reason
end
Spitter.first_terrain=first_terrain

function Spitter.can_aim(layout,x,y,tx,ty)
    local dx,dy=tx-x,ty-y
    if dx*dx+dy*dy>RANGE^2 then return false end
    local _,obstruction=first_terrain(layout,x,y,dx,dy)
    return not obstruction
end

function Spitter.new(ctx)
    local api, warnings, shots = {}, {}, {}
    local next_group_warning={}
    -- Each client projects the same locked world ray through its own camera.
    -- These widgets are presentation only. Their handles and measurements never enter combat.
    local function draw_ray(s)
        y3.player.with_local(function(viewer)
            local function widget(glyph,r,g,b)
                local w=y3.ui.get_ui(viewer,'GameHUD'):create_child('TextLabel')
                w:set_anchor(0.5,0.5)
                w:set_ui_size(40,40)
                w:set_font_size(24)
                w:set_text_alignment('中')
                w:set_text_color(r,g,b)
                w:set_text(glyph)
                GameAPI.set_ui_comp_swallow(viewer.handle,w.handle,false)
                return w
            end
            if not s.hud then
                s.hud={widget('■',118,28,13),widget('■',255,158,38)}
                for _=1,4 do s.hud[#s.hud+1]=widget('▶',255,230,140) end
            end
            local function projected(distance)
                local p=ctx.point(s.x+s.dx*distance,s.y+s.dy*distance)
                local at=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
                return at:get_x(),at:get_y()
            end
            local ax,ay=projected(math.min(60,s.span))
            local bx,by=projected(s.span)
            local vx,vy=bx-ax,by-ay
            local length=math.sqrt(vx*vx+vy*vy)
            local factor=y3.ui.get_window_height()/GameAPI.get_ui_resolution_y()
            if factor<=0 then return end
            -- Projected positions have Y up, while positive widget rotation is clockwise.
            local angle=-math.deg(math.atan(vy,vx))
            -- The Y3 HUD font's filled square at size 24 paints 11.7 design units.
            -- Its surrounding transparent character cell is considerably wider.
            local glyph=11.7*factor
            for i,w in ipairs(s.hud) do
                if i<=2 then
                    w:set_absolute_pos((ax+bx)/2,(ay+by)/2)
                    w:set_widget_relative_scale(length/glyph,(i==1 and 14 or 9)/11.7)
                else
                    local t=(i-2)/4
                    w:set_absolute_pos(ax+vx*t,ay+vy*t)
                end
                w:set_widget_relative_rotation(angle)
                w:set_visible(length>3)
            end
        end)
    end
    local function eligible(hero)
        return hero and ctx.targetable(hero)
    end
    local function event(kind, s, extra)
        ctx.record(kind, ('key=%s source=%d target=%d x=%.2f y=%.2f dx=%.6f dy=%.6f %s')
            :format(s.key,s.source.id,s.target.id,s.x,s.y,s.dx,s.dy,extra or ''))
    end
    local function remove_marks(s)
        for _, mark in ipairs(s.marks) do mark:remove() end
        s.marks = {}
        y3.player.with_local(function()
            for _,w in ipairs(s.hud or {}) do w:remove() end
            s.hud=nil
        end)
    end
    local function paint_warning(s)
        -- Ground-level orange chevrons follow the locked ray and end at the first obstacle.
        local span = SPEED*LIFETIME
        local fraction = first_terrain(ctx.layout,s.x,s.y,s.dx*span,s.dy*span)
        span = math.min(1,fraction)*span
        s.span=span
        local function mark(along)
            s.marks[#s.marks+1] = y3.particle.create {
                type=ARROW_FX, target=ctx.point(s.x+s.dx*along,s.y+s.dy*along),
                angle=s.angle, height=10, scale=0.55, immediate=true}
        end
        for distance=82,span-40,135 do mark(distance) end
        draw_ray(s)
    end
    local function cancel(s, why)
        remove_marks(s)
        if ctx.alive(s.source) then s.source.unit:stop_animation('attack_prepare') end
        event('SPIT_WARN_CANCEL',s,'reason='..why)
    end
    local function finish(s, why, hit, detail)
        s.finished=true
        if s.fx then s.fx:remove(); s.fx=nil end
        ctx.close_ranged(s.source,s.key)
        event('SPIT_END',s,('reason=%s hit=%d detail=%s'):format(why,hit and hit.id or 0,detail or 'none'))
    end

    function api.think(mob,tick,hero,distance)
        if mob.stationary or mob.spit_warning then return end
        local source=mob.actor
        if not eligible(hero) then
            if mob.spit_walking then source.unit:stop(); mob.spit_walking=false end
            return
        end
        local x,y=position(source)
        local tx,ty=position(hero)
        if source.kind~='EN_012' and not Spitter.can_aim(ctx.layout,x,y,tx,ty) then
            if not mob.spit_walking or not source.unit:is_moving() or
                (tick >= mob.spit_path_tick and (tx-mob.spit_goal_x)^2+(ty-mob.spit_goal_y)^2 >= 65^2) then
                source.unit:move_to_pos(hero.unit:get_point())
                mob.spit_walking,mob.spit_path_tick=true,tick+10
                mob.spit_goal_x,mob.spit_goal_y=tx,ty
            end
            return
        end
        if mob.spit_walking or source.unit:is_moving() then source.unit:stop(); mob.spit_walking=false end
        if tick < (mob.spit_ready or 0) then return end
        if mob.grouped and tick<(next_group_warning[hero.id] or 0) then return end
        local windup=mob.grouped and GROUP_WINDUP or WINDUP
        if mob.grouped then next_group_warning[hero.id]=tick+GROUP_SPACING end
        local length=math.sqrt((tx-x)^2+(ty-y)^2)
        local dx,dy=1,0
        if length>0 then dx,dy=(tx-x)/length,(ty-y)/length end
        mob.spit_number=(mob.spit_number or 0)+1
        local s={source=source,target=hero,target_life=hero.life,mob=mob,round=ctx.round(),x=x,y=y,dx=dx,dy=dy,
            angle=source.unit:get_point():get_angle_with(hero.unit:get_point()),fire_at=tick+windup,marks={},
            displacement_revision=source.displacement_revision,
            key=('r%d.v%d.%d'):format(ctx.round(),source.id,mob.spit_number)}
        mob.spit_warning=s
        mob.spit_ready=s.fire_at+RECOVERY
        source.unit:set_facing(s.angle,0)
        -- The seven-second source take finishes its anticipation at release.
        source.unit:play_animation('attack_prepare',7/(windup/20),0,-1,false,true)
        if ctx.actions then ctx.actions.native_clip(source,'windup','attack_prepare',s.key) end
        paint_warning(s)
        warnings[#warnings+1]=s
        event('SPIT_WARN',s,('fire_at=%d marks=%d distance=%.2f'):format(s.fire_at,#s.marks,length))
    end

    local function fire(s, tick)
        if not ctx.open_ranged(s.source,s.key) then cancel(s,'ticket'); return end
        remove_marks(s)
        s.source.unit:play_animation('attack1',1,0,-1,false,true)
        if ctx.actions then ctx.actions.native_clip(s.source,'spit','attack1',s.key,ACID_FX) end
        s.fired=tick
        local socket=ctx.actions and ctx.actions.socket(s.source)
        s.fx=y3.particle.create {type=ACID_FX,target=socket and s.source.unit or ctx.point(s.x,s.y),
            socket=socket,detach=socket~=nil,height=70,
            scale=1.6,angle=s.angle,immediate=true}
        shots[#shots+1]=s
        event('SPIT_FIRE',s,('expires=%d speed=%d'):format(tick+LIFETIME,SPEED))
    end

    local function advance(s, tick, heroes, fraction)
        if tick==s.fired then return end
        local vx,vy=s.dx*SPEED*fraction,s.dy*SPEED*fraction
        local first,reason=first_terrain(ctx.layout,s.x,s.y,vx,vy)
        local chest
        if ctx.chest then
            for _,box in ipairs(ctx.chest.targets()) do
                local t=first_circle(s.x,s.y,vx,vy,box.x,box.y,box.radius+PROJECTILE_RADIUS)
                if t and t<first then first,reason,chest=t,'chest',box end
            end
        end
        local hit
        for _, hero in ipairs(heroes) do
            if eligible(hero) then
                local hx,hy=position(hero)
                local t=first_circle(s.x,s.y,vx,vy,hx,hy,HIT_RADIUS)
                -- Solid scenery wins an exact tie. Equal-distance heroes use their player ID.
                if t and (t<first or (t==first and hit and hero.id<hit.id)) then
                    first,hit,reason=t,hero,'hit'
                end
            end
        end
        local travel=math.min(1,first)
        s.x,s.y=s.x+vx*travel,s.y+vy*travel
        if s.fx then
            s.fx:set_point(ctx.point(s.x,s.y))
            if not s.in_flight then s.fx:set_height(70);s.in_flight=true end
        end
        if hit then
            local ok,why=ctx.ranged(s.source,hit,DAMAGE,s.key)
            finish(s,ok and 'hit' or 'rejected',hit,why)
        elseif reason=='chest' then
            ctx.chest.hit(chest,s.source,s.key,DAMAGE,s.round)
            finish(s,'chest')
        elseif reason then finish(s,reason) end
    end

    -- Only acid and flower shots cancel each other. Test both moving centres at
    -- the same instant. A shot on its release tick is still at its muzzle.
    local function clash_candidates(tick)
        local flowers,contacts={},{}
        for _,s in ipairs(shots) do
            if s.source.kind=='EN_012' then flowers[#flowers+1]=s end
        end
        if #flowers==0 then return contacts end
        for _,acid in ipairs(shots) do
            if acid.source.kind=='EN_005' then
                local av=acid.fired==tick and 0 or SPEED
                for _,flower in ipairs(flowers) do
                    local fv=flower.fired==tick and 0 or SPEED
                    local t=first_circle(acid.x,acid.y,acid.dx*av-flower.dx*fv,
                        acid.dy*av-flower.dy*fv,flower.x,flower.y,2*PROJECTILE_RADIUS)
                    if t then
                        contacts[#contacts+1]={t=t,acid=acid,flower=flower,order=#contacts+1}
                    end
                end
            end
        end
        table.sort(contacts,function(a,b)
            if a.t==b.t then return a.order<b.order end
            return a.t<b.t
        end)
        return contacts
    end

    local function step_shots(tick,heroes)
        local function advance_all(fraction)
            for _,s in ipairs(shots) do
                if not s.finished then
                    if s.round~=ctx.round() then finish(s,'reset')
                    else advance(s,tick,heroes,fraction) end
                end
            end
        end
        -- Advance up to each possible meeting before applying it. An earlier
        -- wall, chest, hero or clash consumes the shot and leaves its peer free.
        local previous
        for _,contact in ipairs(clash_candidates(tick)) do
            local a,b=contact.acid,contact.flower
            if not a.finished and not b.finished then
                if previous~=contact.t then
                    advance_all(contact.t-(previous or 0))
                    previous=contact.t
                end
                if not a.finished and not b.finished then
                    finish(a,'clash',nil,b.key)
                    finish(b,'clash',nil,a.key)
                end
            end
        end
        if previous~=1 then advance_all(1-(previous or 0)) end
        local flying={}
        for _,s in ipairs(shots) do
            if not s.finished then
                if tick-s.fired>=LIFETIME then finish(s,'timeout')
                else flying[#flying+1]=s end
            end
        end
        shots=flying
    end
    function api.step(tick)
        local pending={}
        for _,s in ipairs(warnings) do
            if s.round~=ctx.round() then cancel(s,'reset')
            elseif not ctx.alive(s.source) then cancel(s,'source_dead')
            elseif s.source.displacement_revision~=s.displacement_revision then cancel(s,'source_displaced')
            elseif not eligible(s.target) or s.target.life~=s.target_life then cancel(s,'target_invalid')
            elseif tick>=s.fire_at then
                if s.source.kind=='EN_012' and not Spitter.can_aim(ctx.layout,s.x,s.y,position(s.target)) then
                    cancel(s,'out_of_sight')
                else fire(s,tick) end
            else
                if tick%2==0 then draw_ray(s) end
                pending[#pending+1]=s
            end
            if pending[#pending]~=s then s.mob.spit_warning=nil end
        end
        warnings=pending
        step_shots(tick,ctx.heroes())
    end
    function api.set_ai(on)
        if on then return end
        for _,s in ipairs(warnings) do s.mob.spit_warning=nil; cancel(s,'ai_off') end
        warnings={}
    end
    function api.set_paused(value)
        local speed=value and 0 or 1
        for _,s in ipairs(warnings) do
            for _,mark in ipairs(s.marks) do mark:set_animation_speed(speed) end
        end
        for _,s in ipairs(shots) do
            if s.fx then s.fx:set_animation_speed(speed) end
        end
    end
    function api.reset()
        for _,s in ipairs(warnings) do s.mob.spit_warning=nil; cancel(s,'reset') end
        for _,s in ipairs(shots) do finish(s,'reset') end
        warnings,shots,next_group_warning={},{},{}
    end
    function api.counts() return #warnings,#shots end
    -- Information available to a player watching ground telegraphs and moving projectiles.
    function api.visible_lanes()
        local lanes={}
        for _,s in ipairs(warnings) do
            lanes[#lanes+1]={x=s.x,y=s.y,dx=s.dx,dy=s.dy,span=s.span}
        end
        for _,s in ipairs(shots) do
            lanes[#lanes+1]={x=s.x,y=s.y,dx=s.dx,dy=s.dy,span=SPEED*20}
        end
        return lanes
    end
    return api
end
return Spitter
