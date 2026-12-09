-- Four native viewpoints of the same phase-one warnings. All contacts remain ordinary boss projectiles.
local Fan={}
local function lanes(ctx)
    local found={}
    for _,s in ipairs(ctx.boss.state().attacks.warnings) do
        if s.stage==1 and s.kind=='barrage' then found[#found+1]=s end
    end
    table.sort(found,function(a,b) return a.id<b.id end)
    return found
end

function Fan.record_view(ctx,label,selected)
    if arg.lua_mifa_capture~='yes' then return end
    local ss=selected or lanes(ctx)
    y3.player.with_local(function(owner)
        local seat=owner:get_id()
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        local function project(x,y)
            local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
            return p:get_x(),p:get_y()
        end
        local function visible(w) return w and w.visible and 1 or 0 end
        for _,s in ipairs(ss) do
            local lines={}
            for _,side in ipairs({0,1,-1}) do
                local x,y=s.ox-side*s.dy*s.radius,s.oy+side*s.dx*s.radius
                local x1,y1=project(x,y)
                local x2,y2=project(x+s.dx*s.span,y+s.dy*s.span)
                lines[#lines+1]=('%.3f,%.3f,%.3f,%.3f'):format(x1,y1,x2,y2)
            end
            ctx.record('ART_FAN_PIXELS',('label=%s viewer=%d group=%d key=%s lane=%d warned=%d fire_at=%d width=%d height=%d points=%s')
                :format(label,seat,s.group,s.key,s.id,s.warned,s.fire_at,width,height,table.concat(lines,'|')))
            local cap={}
            local tip_x,tip_y=s.ox+s.dx*s.span,s.oy+s.dy*s.span
            local angle=math.atan(s.dy,s.dx)-math.pi/2
            for i=0,4 do
                local a=angle+i*math.pi/4
                local px,py=project(tip_x+s.radius*math.cos(a),tip_y+s.radius*math.sin(a))
                cap[#cap+1]=('%.3f,%.3f'):format(px,py)
            end
            ctx.record('ART_FAN_CAP_PIXELS',('label=%s viewer=%d key=%s lane=%d points=%s')
                :format(label,seat,s.key,s.id,table.concat(cap,'|')))
        end
        for _,hero in ipairs(ctx.combat.heroes()) do
            local p=hero.unit:get_point()
            local x,y=p:get_x(),p:get_y()
            local sx,sy=project(x,y)
            local b=ctx.feedback.inspect_seat(hero.id)
            ctx.record('ART_FAN_SEAT',('label=%s viewer=%d actor=%d unit=%d x=%.2f y=%.2f sx=%.3f sy=%.3f hp=%.2f nameplate=%d ring=%d arrow=%d')
                :format(label,seat,hero.id,hero.unit:get_id(),x,y,sx,sy,hero.unit:get_hp(),
                        visible(b and b.label),visible(b and b.ring),visible(b and b.arrow)))
        end
        ctx.record('ART_FAN_LAYERS',('label=%s viewer=%d areas=%d player_shots=%d density=%s time_ns=%s')
            :format(label,seat,#ctx.combat.area.instances(),#ctx.combat.projectiles(),ctx.feedback.inspect().density,tostring(python.debug_ns_timestamp())))
    end)
end

function Fan.run(ctx,wait,await,check,owners,capture)
    local heroes=ctx.combat.heroes()
    local first=lanes(ctx)
    assert(#heroes==4 and #first==3,'expected the first four-player barrage')
    local function capture_at(warning,offset,requested)
        await(function() return ctx.tick()>=warning.warned+offset end,32,'four-seat warning frame')
        local actual=ctx.tick()-warning.warned
        local label=requested
        if actual~=offset then label=requested..'_actual_plus'..actual end
        ctx.record('ART_FAN_SAMPLE',('label=%s requested=%s group=%d warned=%d expected_offset=%d actual_offset=%d')
            :format(label,requested,warning.group,warning.warned,offset,actual))
        Fan.record_view(ctx,label)
        capture(ctx,label)
        assert(actual==offset,('late warning screenshot: %s at +%d'):format(requested,actual))
    end
    local first_positions={}
    for i,h in ipairs(heroes) do
        local p=h.unit:get_point()
        first_positions[i]={p:get_x(),p:get_y()}
    end
    for _,t in ipairs({0,2,5,12}) do
        capture_at(first[2],t,t==0 and 'danger_mix' or 'fan1_t'..t)
        for i,h in ipairs(heroes) do
            local p=h.unit:get_point()
            local dx,dy=p:get_x()-first_positions[i][1],p:get_y()-first_positions[i][2]
            assert(dx*dx+dy*dy<1,('first barrage camera subject moved: P%d +%d'):format(i,t))
        end
    end
    -- Leave four further battle ticks for the last native readback before moving anyone.
    await(function() return ctx.tick()>=first[2].warned+16 end,16,'first barrage camera hold')
    assert(ctx.tick()<first[2].fire_at,'first barrage already fired before positioning')
    local function place(h,x,y)
        h.unit:stop()
        h.unit:set_point(ctx.point(x,y),false)
    end
    local function probe(ss,round)
        local center,upper,lower=ss[2],ss[1],ss[3]
        local roles=round==1 and {
            {center,365,44,true},{center,430,-56,false},{upper,490,44,true},{lower,490,-56,false},
        } or {
            {center,430,-56,false},{center,365,44,true},{upper,490,56,false},{lower,490,-44,true},
        }
        for seat,role in ipairs(roles) do
            local s,d,o=role[1],role[2],role[3]
            assert(d+10<s.span)
            local h=heroes[seat]
            place(h,s.ox+s.dx*d-s.dy*o,s.oy+s.dy*d+s.dx*o)
            local p=h.unit:get_point()
            local x,y=p:get_x(),p:get_y()
            local offset=(y-s.oy)*s.dx-(x-s.ox)*s.dy
            role.hp=h.unit:get_hp()
            ctx.record('ART_FAN_PROBE',('wave=%d group=%d seat=%d key=%s expected=%s x=%.3f y=%.3f offset=%.3f radius=%d hp=%.3f')
                :format(round,s.group,seat,s.key,role[4] and 'hit' or 'safe',x,y,offset,s.radius,role.hp))
            check(('fan_position_%d_p%d'):format(round,seat),math.abs(offset-o)<2 and (math.abs(offset)<=s.radius)==role[4])
        end
        if round==2 then
            local boss=ctx.boss.state().actor
            for _,h in ipairs(heroes) do assert(ctx.combat.cast_spell(h,'SP_013',boss)) end
            for _,t in ipairs({3,4,17}) do
                capture_at(center,t,'fan2_t'..t)
            end
        end
        await(function() return ctx.tick()>=center.fire_at+20 end,70,'four-seat native volley')
        for seat,role in ipairs(roles) do
            local observed=0
            for _,s in ipairs(ss) do
                if ctx.art_fan_hits[s.key]==seat then observed=observed+1 end
            end
            local hp=heroes[seat].unit:get_hp()
            local expected=role[4]
            local keyed=ctx.art_fan_hits[role[1].key]==seat
            ctx.record('ART_FAN_RESULT',('wave=%d group=%d seat=%d expected=%s key=%s keyed=%d received=%d hp_before=%.3f hp_after=%.3f')
                :format(round,center.group,seat,expected and 'hit' or 'safe',role[1].key,keyed and 1 or 0,observed,role.hp,hp))
            check(('fan_contact_%d_p%d'):format(round,seat),expected and keyed and observed==1 or not expected and observed==0)
        end
    end
    probe(first,1)
    ctx.feedback.set_density('full')
    local full_before_second
    y3.player.with_local(function()
        full_before_second=ctx.feedback.inspect().density=='full'
    end)
    local boss=ctx.boss.state().actor.unit:get_point()
    for i,h in ipairs(heroes) do
        place(h,boss:get_x()-(i==1 and 345 or 480),boss:get_y()+(i==1 and 0 or (i-3)*110))
    end
    local second
    await(function()
        second=lanes(ctx)
        return #second==3 and second[1].group~=first[1].group
    end,96,'second four-seat three-lane barrage')
    probe(second,2)
    -- The remaining shot can cross the rear camera positions. Keep everyone
    -- stationary until it has travelled beyond the farthest of those positions.
    await(function()return ctx.tick()>=second[2].fire_at+34 end,24,'rear camera positions clear of the prior volley')
    -- Reproduce the single-seat aiming line while moving the three other
    -- overhead bars off the luminous wing. The boss animation and clock stay live.
    local bx,by=boss:get_x(),boss:get_y()
    local rear={{-540,0},{-700,-340},{-680,330},{-830,70}}
    for i,h in ipairs(heroes) do place(h,bx+rear[i][1],by+rear[i][2]) end
    local third
    await(function()
        third=lanes(ctx)
        return #third==3 and third[1].group~=second[1].group
    end,96,'unobscured wing volley')
    local w=third[2]
    place(heroes[1],w.ox+w.dx*365-w.dy*44,w.oy+w.dy*365+w.dx*44)
    for _,t in ipairs({1,3,6,10}) do
        capture_at(w,t,'wing3_t'..t)
    end
    await(function()return ctx.tick()>=w.fire_at+15 end,60,'wing comparison volley released')
    check('fan_wing_comparison_fired',ctx.art_fan_hits[w.key]==1)
    owners('fan_full_before_second_warning',function() return full_before_second end)
end
return Fan
