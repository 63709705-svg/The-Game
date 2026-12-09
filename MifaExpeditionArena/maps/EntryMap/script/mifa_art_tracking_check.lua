-- Four native viewpoints. The boss picks the target, schedules and fires normally.
local Tracking={}

local function find(list,key,kind,stage)
    for _,s in ipairs(list) do
        if s.stage==(stage or 2) and s.kind==kind and (not key or key==s.key) then return s end
    end
end

local function sample(ctx,w,shot,label,capture)
    y3.player.with_local(function(viewer)
        local function project(x,y)
            local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
            return ('%.3f,%.3f'):format(p:get_x(),p:get_y())
        end
        local nx,ny=-w.dy*w.radius,w.dx*w.radius
        local ex,ey=w.ox+w.dx*w.span,w.oy+w.dy*w.span
        local points={project(w.ox,w.oy),project(ex,ey),
            project(w.ox+nx,w.oy+ny),project(ex+nx,ey+ny),
            project(w.ox-nx,w.oy-ny),project(ex-nx,ey-ny)}
        local caps={}
        local angle=math.atan(w.dy,w.dx)
        for half=1,2 do
            local cx,cy=w.ox,w.oy
            local a=angle+math.pi/2
            if half==2 then cx,cy=ex,ey;a=angle-math.pi/2 end
            for i=0,4 do
                caps[#caps+1]=project(cx+w.radius*math.cos(a+i*math.pi/4),cy+w.radius*math.sin(a+i*math.pi/4))
            end
        end
        local seat=viewer:get_id()
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        local actors,plates={},{}
        for id=1,4 do
            local h=ctx.combat.hero(id)
            local p=(h.ghost_unit or h.unit):get_point()
            actors[h.id]=project(p:get_x(),p:get_y())
            local b=ctx.feedback.inspect_seat(h.id)
            plates[h.id]=b and b.label and b.label.visible and ('%.3f,%.3f'):format(b.label.x,b.label.y) or 'off'
        end
        local shot_pos=shot and project(shot.x,shot.y) or 'none'
        if shot then
            local x,y,dx,dy=shot.x,shot.y,shot.dx,shot.dy
            local trail={shot_pos,project(x-80*dx,y-80*dy),
                project(x-36*dx-24*dy,y-36*dy+24*dx),project(x-36*dx+24*dy,y-36*dy-24*dx)}
            ctx.record('ART_TRACK_FLIGHT',('label=%s viewer=%d key=%s fired=%d offset=%d x=%.3f y=%.3f dx=%.5f dy=%.5f points=%s')
                :format(label,seat,w.key,shot.fired,ctx.tick()-shot.fired,x,y,dx,dy,table.concat(trail,'|')))
        end
        ctx.record('ART_TRACK_FRAME',('label=%s viewer=%d key=%s group=%d target=%d life=%d warned=%d fire_at=%d offset=%d width=%d height=%d scale=%.5f areas=%d shots=%d density=%s lines=%s caps=%s feet=%s plates=%s shot_pos=%s time_ns=%s')
            :format(label,seat,w.key,w.group,w.target_id,w.target_life,w.warned,w.fire_at,ctx.tick()-w.warned,
                width,height,height/GameAPI.get_ui_resolution_y(),#ctx.combat.area.instances(),#ctx.combat.projectiles(),
                ctx.feedback.inspect().density,table.concat(points,'|'),table.concat(caps,'|'),
                table.concat(actors,'|'),table.concat(plates,'|'),shot_pos,tostring(python.debug_ns_timestamp())))
    end)
    capture(ctx,label)
end

function Tracking.run(ctx,wait,await,check,place,capture)
    local c,b=ctx.combat,ctx.boss
    local combined=arg.lua_mifa_stage3_warning=='yes'
    local rescue=arg.lua_mifa_rescue_odd=='yes'
    local stage=combined and 3 or 2
    local prefix='track'..stage..'_'
    local actor=b.state().actor
    local bp=actor.unit:get_point()
    local bx,by=bp:get_x(),bp:get_y()
    local heroes=c.heroes()
    local offsets={{-555,-165},{-395,25},{-545,150},{-610,8}}
    if rescue then offsets[3]={-660,265};offsets[4]={-650,140} end
    for i,h in ipairs(heroes) do
        h.unit:set_hp(h.unit:get_attr('最大生命'))
        place(h,bx+offsets[i][1],by+offsets[i][2])
    end
    local hp=math.floor(b.state().max_hp*(combined and .32 or .62))
    ctx.record('ART_TRACK_FIXTURE',('phase=before_transition boss=%d hp_before=%.2f hp_set=%d'):format(actor.id,actor.unit:get_hp(),hp))
    actor.unit:set_hp(hp)
    await(function() return b.state().phase==stage end,10,'boss health transition')
    if not combined then
        await(function() return find(b.state().attacks.warnings,nil,'barrage')~=nil end,100,'phase two opening fan')
    end
    local state=b.state()
    local due=math.max(state.attacks.next_attack,state.transition_until)
    local function go(tick)
        await(function() return ctx.tick()>=tick end,130,'tracking sample')
    end
    local function cast_four()
        for _,h in ipairs(heroes) do
            if c.alive(h) then
                assert(c.cast_spell(h,'SP_013',actor),'living vortex caster')
                assert(c.cast(h,actor),'ordinary cast')
            else
                assert(rescue and h.id==3 and h.ghost,'unexpected downed caster')
            end
        end
    end
    go(due-12)
    cast_four()
    go(due-2)
    cast_four()
    if rescue then
        go(due-1)
        heroes[3].unit:kill_by(actor.unit)
        check('paired_down_before_warning',ctx.tick()==due-1 and heroes[3].ghost and ctx.rescue.state().remaining==1)
    end
    local lock
    await(function()
        lock=find(b.state().attacks.warnings,nil,'tracking',stage)
        return lock~=nil
    end,12,'first tracking warning')
    check('tracking_four_full_density',lock.target_id==2 and ctx.feedback.inspect().density=='full' and #c.area.instances()>=4)
    check('tracking36_scheduled',lock.fire_at-lock.warned==36)
    local fan={}
    if combined then
        for _,s in ipairs(b.state().attacks.warnings) do
            if s.stage==stage and s.group==lock.group and s.kind=='barrage' then
                assert(s.warned==lock.warned and s.fire_at==lock.warned+28 and s.target_id==lock.target_id)
                fan[#fan+1]=s
            end
        end
        check('paired_warning_same_group_five_lanes',#fan==5)
    end
    local function take(label,shot)
        label=prefix..label
        if rescue then require('mifa_art_rescue_check').frame(ctx,label,lock) end
        if combined then require('mifa_art_fan_check').record_view(ctx,label,fan) end
        sample(ctx,lock,shot,label,capture)
    end
    if rescue then
        local t=ctx.rescue.state().targets[3]
        check('paired_rescue_p4_same_tick',ctx.tick()==lock.warned and t and t.progress==1 and t.helpers==1)
    end
    take('lock')
    if not combined then
        go(lock.warned+12)
        take('12')
    end
    go(lock.warned+16)
    local marked=heroes[lock.target_id]
    place(marked,bx+offsets[lock.target_id][1],by+offsets[lock.target_id][2]+145)
    cast_four()
    go(lock.warned+(combined and 20 or 28))
    local pending=find(b.state().attacks.warnings,lock.key,'tracking',stage)
    check('tracking_same_life_after_move',pending and pending.target_id==marked.id and pending.target_life==marked.life)
    take('moved')
    if combined then
        go(lock.warned+28)
        local released=b.state().attacks.shots
        for _,lane in ipairs(fan) do
            local shot=find(released,lane.key,'barrage',stage)
            assert(shot and shot.fired==lane.fire_at,'missing scheduled native barrage projectile')
        end
        check('paired_five_fired_tracking_pending',find(b.state().attacks.warnings,lock.key,'tracking',stage)~=nil)
        if not rescue then
            go(lock.warned+32)
            take('after_fan')
        end
    end
    go(lock.fire_at-3)
    cast_four() -- Keep four live spell areas under the flight and homing screenshots as well.
    go(lock.fire_at-1)
    check('tracking_still_warning_at35',find(b.state().attacks.warnings,lock.key,'tracking',stage) and
        not find(b.state().attacks.shots,lock.key,'tracking',stage))
    go(lock.fire_at)
    local fired=find(b.state().attacks.shots,lock.key,'tracking',stage)
    check('tracking36_native_fire',fired and fired.fired==lock.warned+36 and not find(b.state().attacks.warnings,lock.key,'tracking',stage))
    go(lock.fire_at+4)
    local straight=find(b.state().attacks.shots,lock.key,'tracking',stage)
    check('tracking_initial_direction',straight and math.abs(straight.dx-lock.dx)+math.abs(straight.dy-lock.dy)<.001)
    -- The narrower eight-tick gap between the two releases needs its own native PNG.
    -- Four reads per viewer leave time to finish that readback before capturing the turn.
    if not combined then take('flight4',straight) end
    go(lock.fire_at+13)
    local turned=find(b.state().attacks.shots,lock.key,'tracking',stage)
    check('tracking_turns_to_moved_target',turned and math.abs(turned.dx*lock.dy-turned.dy*lock.dx)>.04)
    if rescue then
        check('tracking_live_rescuers_areas_during_turn',#c.area.instances()>=3)
    else
        check('tracking_four_areas_during_turn',#c.area.instances()>=4)
    end
    take('turn13',turned)
    ctx.record('ART_TRACK_RESULT',('key=%s group=%d target=%d life=%d warned=%d fired=%d delta=%d span=%.2f radius=%.2f first_dx=%.5f first_dy=%.5f turn_dx=%.5f turn_dy=%.5f')
        :format(lock.key,lock.group,lock.target_id,lock.target_life,lock.warned,fired.fired,fired.fired-lock.warned,lock.span,lock.radius,
            straight.dx,straight.dy,turned.dx,turned.dy))
end
return Tracking
