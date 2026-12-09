-- Private two-client flower acceptance. The arena clock and the wave director run normally.
local Check={}
local Spitter=require 'mifa_spitter'

local function sites(ctx,x,y,axis)
    local layout=ctx.layout
    local function safe(px,py)
        if not layout.contains(px,py,52) then return false end
        for _,r in ipairs(layout.obstacles) do
            if (px-r.x)^2+(py-r.y)^2<(r.radius+52)^2 then return false end
        end
        local chest=ctx.chest and ctx.chest.target()
        return not chest or (px-chest.x)^2+(py-chest.y)^2>180^2
    end
    local clear,edge,other,near,rock
    local axes={{1,0},{-1,0},{0,1},{0,-1}}
    for _,v in ipairs(axis and {axes[axis]} or axes) do
        local function at(n) return {x=x+n*v[1],y=y+n*v[2]} end
        local a,b,c,e=at(760),at(761),at(960),at(150)
        local box=ctx.chest and ctx.chest.target()
        local ray=true
        if box then
            local q=math.max(0,math.min(760,(box.x-x)*v[1]+(box.y-y)*v[2]))
            ray=(x+q*v[1]-box.x)^2+(y+q*v[2]-box.y)^2>100^2
        end
        if ray and safe(a.x,a.y) and safe(b.x,b.y) and safe(c.x,c.y) and safe(e.x,e.y)
            and Spitter.can_aim(layout,x,y,a.x,a.y) then clear,edge,other,near=a,b,c,e;break end
    end
    for radius=300,740,40 do
        for deg=0,357,3 do
            local px=math.floor(x+radius*math.cos(math.rad(deg))+.5)
            local py=math.floor(y+radius*math.sin(math.rad(deg))+.5)
            local t,reason=Spitter.first_terrain(layout,x,y,px-x,py-y)
            if reason=='rock' and safe(px,py) then rock={x=px,y=py,t=t};break end
        end
        if rock then break end
    end
    if clear and rock then return {clear=clear,edge=edge,other=other,near=near,rock=rock} end
end

function Check.start(ctx)
    local count=ctx.expected_players
    assert(count==1 or count==2)
    local solo=count==1
    local role_view=ctx.role_view or {inspect=ctx.round_view.inspect_roles,test_native_click=ctx.round_view.test_native_click}
    local events={}
    local watch={SPIT_WARN=true,SPIT_WARN_CANCEL=true,SPIT_FIRE=true,SPIT_END=true,DAMAGE_APPLIED=true,
        EXPEDITION_SPAWN=true,XP_ORB_DROP=true,XP_TEAM=true,CHEST_END=true}
    local function last(kind,pred)
        local rows=events[kind] or {}
        for i=#rows,1,-1 do if pred(rows[i]) then return rows[i] end end
    end
    local function capture(mark)
        if arg.lua_mifa_capture~='yes' then return end
        y3.player.with_local(function(p)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('flower_%s_p%d_%s'):format(ctx.run,p:get_id(),mark),1280,720)
        end)
    end
    require('mifa_native_scenario').start(ctx,'FLOWER',540,function(wait,await,check,owners)
        local combat,enemy,growth=ctx.combat,ctx.enemies,ctx.growth
        owners('camp_ready',function(id)
            return #ctx.roster()==count and ctx.round_view.inspect().visible and (ctx.role_selection.chosen(id) or role_view.inspect().visible)
        end)
        owners('choose_role',function(id)return ctx.role_selection.chosen(id) or role_view.test_native_click('CH_001') end)
        await(function()return ctx.training.state(1).can_start end,150,'roles_not_confirmed')
        wait(10)
        await(function()
            if ctx.training.phase()=='battle' then return true end
            y3.player.with_local(function(p) if p:get_id()==1 then ctx.round_view.test_native_click('start') end end)
        end,160,'camp_start')
        local h={combat.hero(1),combat.hero(2)}
        local function place(id,p)
            h[id].unit:stop()
            h[id].unit:set_point(ctx.point(p.x,p.y),false)
        end
        local function pos(u)
            local p=u:get_point()
            return p:get_x(),p:get_y()
        end
        combat.set_autocast(false)
        enemy.set_ai(false)
        place(1,{x=-300,y=-2200})
        if not solo then place(2,{x=-400,y=-2300}) end
        if ctx.flower_seek then ctx.flower_seek() end
        ctx.record('FLOWER_CLOCK','director=ordinary spawning=on ai=off autocast=off prune=without_death owners='..count..' seek='..(ctx.flower_seek and 1 or 0))
        local flower,spots,sx,sy
        await(function()
            for _,a in ipairs(combat.enemies()) do
                if a.kind=='EN_012' then
                    local x,y=pos(a.unit)
                    local s=sites(ctx,x,y)
                    if s then flower,spots,sx,sy=a,s,x,y
                    else ctx.record('FLOWER_SITE_SKIP',('actor=%d x=%g y=%g reason=no_safe_rock_and_boundary'):format(a.id,x,y))
                        combat.remove(a,'flower_geometry_sample') end
                elseif ctx.tick()>=4550 then combat.remove(a,'flower_fixture_isolate') end
            end
            return flower~=nil
        end,7400,'natural_sentry_with_rock')
        local function mine(r)return r.source==flower.id end
        local function matching(kind,key)return last(kind,function(r)return r.key==key end) end
        local spawn=assert(last('EXPEDITION_SPAWN',function(r)return r.actor==flower.id end))
        check('real_stage_three',spawn.selected=='EN_012' and spawn.tick>=4800 and spawn.sentry_alive==0 and spawn.ranged_alive<spawn.ranged_cap,
            ('actor=%d native=%d tick=%d point=%s x=%g y=%g'):format(flower.id,flower.unit:get_id(),spawn.tick,spawn.point,sx,sy))
        local function loc(p)return ('%.2f,%.2f'):format(p.x,p.y) end
        ctx.record('FLOWER_SITES',('source=%d home=%g,%g clear=%s edge=%s far=%s rock=%s rock_fraction=%.6f')
            :format(flower.id,sx,sy,loc(spots.clear),loc(spots.edge),loc(spots.other),loc(spots.rock),spots.rock.t))
        local cap,reason
        for _,candidate in ipairs({spots.near,spots.clear,{x=sx,y=sy}}) do
            cap,reason=enemy.spawn(candidate.x,candidate.y,{kind='EN_012',fixture=true})
            if cap or reason=='sentry_cap' then break end
        end
        check('explicit_second_rejected',not cap and reason=='sentry_cap','reason='..tostring(reason))
        local maxdev,samples,moving=0,0,0
        local tracking=y3.timer.loop(.05,function()
            if not combat.alive(flower) then return end
            local x,y=pos(flower.unit)
            maxdev=math.max(maxdev,math.sqrt((x-sx)^2+(y-sy)^2))
            samples=samples+1
            if flower.unit:is_moving() then moving=moving+1 end
        end)
        await(function()
            for _,a in ipairs(combat.enemies()) do if a~=flower then combat.remove(a,'flower_fixture_isolate') end end
            return last('EXPEDITION_SPAWN',function(r)return r.tick>spawn.tick and r.sentry_alive==1 and r.selected=='EN_005' and r.actor>0 end)
        end,450,'later_director_ranged_spawn')
        enemy.set_spawning(false)
        for _,a in ipairs(combat.enemies()) do if a~=flower then combat.remove(a,'flower_fixture_isolate') end end
        check('director_sentry_cap',#enemy.targets()==1,'ordinary_ranged_followup=EN_005')
        -- Y3 may round a teleport outward by roughly 1e-8 cm on its next physics pulse.
        -- Use measured native coordinates and the production predicate. Prefer an exact representable edge.
        local best,best_error,best_axis,best_command
        local function sample(candidate,dist,axis,detail)
            local ux,uy=(candidate.clear.x-sx)/760,(candidate.clear.y-sy)/760
            local target={x=sx+dist*ux,y=sy+dist*uy}
            place(1,target)
            local actual,inside
            for frame=0,5 do
                local x,y=pos(flower.unit)
                local px,py=pos(h[1].unit)
                local ax,ay=px-x,py-y
                local square=ax*ax+ay*ay
                actual=math.sqrt(square)
                inside=Spitter.can_aim(ctx.layout,x,y,px,py)
                if detail or frame==5 then
                    ctx.record('FLOWER_BOUNDARY',('axis=%d frame=%d requested=%.10f actual=%.12f square_delta=%.12f x=%.12f y=%.12f sx=%.12f sy=%.12f aim=%d')
                        :format(axis,frame,dist,actual,square-760^2,px,py,x,y,inside and 1 or 0))
                end
                if frame<5 then wait(1) end
            end
            return target,actual,inside
        end
        for axis=1,4 do
            local candidate=sites(ctx,sx,sy,axis)
            if candidate then
                for _,dist in ipairs({760,759.999999999,759.999999995,759.99999999,759.999999975,759.9999999}) do
                    local command,actual,in_range=sample(candidate,dist,axis,false)
                    local delta=math.abs(actual-760)
                    if in_range and delta<.000002 and (not best_error or delta<best_error) then
                        best,best_error,best_axis,best_command=candidate,delta,axis,command
                    end
                end
            end
        end
        assert(best,'no_representable_inside_edge')
        local ux,uy=(best.clear.x-sx)/760,(best.clear.y-sy)/760
        for _,d in ipairs({759.999,760,760.001,761}) do
            local accepted=Spitter.can_aim(ctx.layout,sx,sy,sx+ux*d,sy+uy*d)
            ctx.record('FLOWER_EXACT_GEOMETRY',('axis=%d distance=%.3f aim=%d'):format(best_axis,d,accepted and 1 or 0))
            assert(accepted==(d<=760),'exact_geometric_threshold')
        end
        for _,dist in ipairs({759.999,760,760.001,760.999,761,761.001}) do
            local _,actual,in_range=sample(best,dist,best_axis,true)
            if dist~=760 then assert(in_range==(dist<760) and math.abs(actual-dist)<.001,'native_edge_sweep') end
        end
        spots=best
        spots.clear=best_command
        ctx.record('FLOWER_BOUNDARY_SELECTED',('axis=%d abs_error_cm=%.12f x=%.12f y=%.12f'):format(best_axis,best_error,best_command.x,best_command.y))
        ctx.record('FLOWER_SITES_SELECTED',('source=%d home=%g,%g clear=%s edge=%s far=%s rock=%s rock_fraction=%.6f')
            :format(flower.id,sx,sy,loc(spots.clear),loc(spots.edge),loc(spots.other),loc(spots.rock),spots.rock.t))
        local function positioned(id,p,name)
            place(id,p)
            local x,y=pos(h[id].unit)
            local dx,dy=x-sx,y-sy
            local t,block=Spitter.first_terrain(ctx.layout,sx,sy,dx,dy)
            ctx.record('FLOWER_PLACE',('stage=%s seat=%d x=%g y=%g dist=%.3f obstruction=%s fraction=%g'):format(name,id,x,y,math.sqrt(dx*dx+dy*dy),block or 'clear',t))
            assert(math.abs(p.x-x)<1 and math.abs(p.y-y)<1,'native_position_'..name)
        end
        positioned(1,spots.clear,'lock1')
        if not solo then positioned(2,spots.rock,'occluded2') end
        enemy.set_ai(true)
        local prev
        local function warning(seat)
            local w
            local start=ctx.tick()
            await(function()
                local dt=ctx.tick()-start
                if (dt>=1 and dt<=30) or dt==60 or dt==100 then
                    local x,y=pos(flower.unit)
                    local gx,gy=pos(h[seat].unit)
                    local vx,vy=gx-x,gy-y
                    local _,block=Spitter.first_terrain(ctx.layout,x,y,vx,vy)
                    local t=enemy.target(flower)
                    ctx.record('FLOWER_AIM_PROBE',('delay=%d seat=%d target=%d eligible=%d heroes=%d src=%.8f,%.8f pos=%.8f,%.8f dist=%.8f ray=%s can_aim=%d invulnerable=%d moving=%d source_alive=%d')
                        :format(dt,seat,t and t.id or 0,combat.targetable(h[seat]) and 1 or 0,#combat.heroes(),x,y,gx,gy,math.sqrt(vx*vx+vy*vy),
                        block or 'clear',Spitter.can_aim(ctx.layout,x,y,gx,gy) and 1 or 0,h[seat].unit:has_state('无敌') and 1 or 0,h[seat].unit:is_moving() and 1 or 0,combat.alive(flower) and 1 or 0))
                end
                w=last('SPIT_WARN',mine)
                return w and w.key~=prev and w.target==seat
            end,200,'missing_warning_P'..seat)
            prev=w.key
            assert(w.fire_at==w.tick+30,'director_windup')
            return w
        end
        local function cancel(w,seat,point,stage)
            await(function()return ctx.tick()>=w.fire_at-2 end,40,'wait_windup')
            positioned(seat,point,stage)
            await(function()return matching('SPIT_WARN_CANCEL',w.key) end,45,'missing_cancel_'..stage)
            local receipt=matching('SPIT_WARN_CANCEL',w.key)
            check(stage,receipt.reason=='out_of_sight' and not matching('SPIT_FIRE',w.key),
                ('key=%s warn=%d cancel=%d'):format(w.key,w.tick,receipt.tick))
        end
        local function fired(seat)
            local a=warning(seat)
            await(function()return matching('SPIT_FIRE',a.key) end,50,'missing_fire')
            local f=matching('SPIT_FIRE',a.key)
            check('windup_'..a.key,f.tick-a.tick==30 and f.speed==24 and f.expires-f.tick==56,
                ('key=%s warn=%d fire=%d speed=%d expiry=%d'):format(a.key,a.tick,f.tick,f.speed,f.expires))
            return a
        end
        local function health_hit(seat,label)
            local before=h[seat].unit:get_hp()
            local peer=not solo and h[3-seat].unit:get_hp() or -1
            local a=fired(seat)
            await(function()return matching('SPIT_END',a.key) end,75,'missing_native_hit_'..seat)
            local hit=matching('SPIT_END',a.key)
            check(label,hit.reason=='hit' and hit.hit==seat and (solo or h[3-seat].unit:get_hp()==peer) and before-h[seat].unit:get_hp()==8,
                ('key=%s target=%d peer_hp=%.2f before=%.2f after=%.2f'):format(a.key,seat,peer,before,h[seat].unit:get_hp()))
        end
        local w=warning(1);capture('warn');cancel(w,1,spots.edge,'range_761')
        if not solo then positioned(2,spots.other,'far2') end
        positioned(1,spots.clear,'relock1')
        w=warning(1);cancel(w,1,spots.rock,'rock_cancel')
        positioned(1,spots.clear,'hit1')
        health_hit(1,'native_hp_p1')
        positioned(1,spots.edge,'far1')
        local begin=ctx.tick()
        local nw,nf=#(events.SPIT_WARN or {}),#(events.SPIT_FIRE or {})
        await(function()return ctx.tick()>=begin+110 end,150,'far_wait')
        local warns,shots=enemy.ranged_counts()
        check(solo and 'sole_outside' or 'both_outside',nw==#(events.SPIT_WARN or {}) and nf==#(events.SPIT_FIRE or {}) and warns==0 and shots==0,
            ('from=%d until_tick=%d new_warn=%d new_fire=%d'):format(begin,ctx.tick(),#(events.SPIT_WARN or {})-nw,#(events.SPIT_FIRE or {})-nf))
        if solo then
            positioned(1,spots.clear,'return_to_range')
        else
            positioned(1,spots.rock,'occluded1');positioned(2,spots.edge,'edge2')
            wait(12)
            positioned(2,spots.clear,'lock2')
            w=warning(2);cancel(w,2,spots.edge,'p2_range_761')
            positioned(1,spots.other,'isolated_p2')
            positioned(2,spots.clear,'relock2');w=warning(2);cancel(w,2,spots.rock,'p2_rock_cancel')
            positioned(2,spots.clear,'hit2')
            health_hit(2,'native_hp_p2')
        end
        w=fired(count);wait(2)
        local box=assert(ctx.chest.target(),'ordinary_chest_missing')
        assert(box.source=='natural','ordinary_chest')
        place(1,box)
        await(function()return growth.paused() end,35,'choice_not_paused')
        local t=ctx.tick()
        local function lane()
            local a,b=enemy.ranged_counts()
            assert(a==0 and b==1,'one_inflight')
            return assert(enemy.visible_lanes()[1])
        end
        local l=lane()
        capture('pause')
        wait(50)
        local l2=lane()
        check('paused_shot',ctx.tick()==t and l.x==l2.x and l.y==l2.y and not matching('SPIT_END',w.key),
            ('key=%s tick1=%d tick2=%d x1=%.3f y1=%.3f x2=%.3f y2=%.3f frames=50 chest=%s'):format(w.key,t,ctx.tick(),l.x,l.y,l2.x,l2.y,box.id))
        if solo then positioned(1,spots.clear,'restore_shot_target') end
        owners('chest_card',function(id)
            local choice=growth.choice_state(id)
            if not choice then return false end
            if choice.submitted or (choice.active and not choice.seq) then return true end
            return ctx.choice_view.test_native_click(1)
        end)
        await(function()return not growth.paused() end,170,'both_cards_resume')
        await(function()return matching('SPIT_END',w.key) end,75,'resume_no_hit')
        local resumed=matching('SPIT_END',w.key)
        check('same_shot_resumed',resumed.reason=='hit' and resumed.hit==count and resumed.tick>t,'key='..w.key..' hit_tick='..resumed.tick)
        enemy.set_ai(false)
        check('rooted',maxdev<.1 and moving==0 and samples>150 and flower.unit:has_state('禁止移动'),
            ('samples=%d max_cm=%.3f moving=%d native=%d'):format(samples,maxdev,moving,flower.unit:get_id()))
        tracking:remove()
        local xp=growth.state().total
        place(1,spots.near)
        if not solo then place(2,spots.other) end
        for i=1,12 do
            if not combat.alive(flower) then break end
            combat.cast(h[1],flower);wait(18)
        end
        await(function()return last('XP_ORB_DROP',mine) end,80,'missing_real_death_drop')
        local orb=last('XP_ORB_DROP',mine)
        local dup,why=growth.on_enemy_death(flower,sx,sy)
        check('native_death_once',flower.death_recorded and orb.amount==6 and not dup and why=='already_dropped',
            ('source=%d id=%s amount=%d replay=%s'):format(flower.id,orb.id,orb.amount,why))
        place(1,orb)
        await(function()return last('XP_TEAM',function(r)return r.id==orb.id end) end,110,'missing_pickup')
        local q=last('XP_TEAM',function(r)return r.id==orb.id end)
        local again=growth.try_pickup(orb.id,count)
        check('unique_six_xp',not again and q.base==6 and q.gained==6 and growth.state().total==xp+6,
            ('id=%s before=%d after=%d gained=%d'):format(orb.id,xp,growth.state().total,q.gained))
        owners('local_receipt',function(id)
            ctx.record('FLOWER_OWNER',('viewer=%d actor=%d orb=%s xp=%d key=%s'):format(id,flower.id,orb.id,growth.state().total,w.key))
            return true
        end)
        capture('reward')
    end)
    return function(kind,detail,_,tick)
        if not watch[kind] then return end
        local row={tick=tick}
        for k,v in (detail or ''):gmatch('([%w_]+)=([^%s]+)') do row[k]=tonumber(v) or v end
        local rows=events[kind] or {};rows[#rows+1]=row;events[kind]=rows
    end
end
return Check
