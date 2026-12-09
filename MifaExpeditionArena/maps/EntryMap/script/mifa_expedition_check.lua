-- Two repeatable solo playthroughs. Only movement orders and clicks on rendered cards
-- are scripted. Enemy AI, damage, shards, spell choices and the battle clock run normally.
local Check={}
local patrol={{750,240},{500,-850},{-820,-800},{-740,500}}
local directions={}
for i=0,15 do directions[i+1]={math.cos(i*math.pi/8),math.sin(i*math.pi/8)} end
local function length(x,y) return math.sqrt(x*x+y*y) end
local function point_of(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function nearby(ctx,x,y)
    local list,ranged={},0
    for _,a in ipairs(ctx.combat.enemies()) do
        if ctx.combat.alive(a) then
            local ex,ey=point_of(a)
            list[#list+1]={x=ex,y=ey,kind=a.kind,d=length(x-ex,y-ey),unit=a.unit}
            if a.kind=='EN_005' or a.kind=='EN_012' then ranged=ranged+1 end
        end
    end
    return list,ranged
end
function Check.survey(ctx,wait,check,campaign,visit)
    local h=ctx.combat.hero(1)
    local last_battle,control,frame,way,last_sample,last_order=-1,0,0,1,-1,-30
    local mode='patrol'
    local pending,seen_at,clicked=nil,0,nil
    local captured,queued={},nil
    local took_hit=false
    local count=ctx.expected_players
    local capture=arg.lua_mifa_capture=='yes' and count==1 and not visit
    local function screenshot(label,w,height)
        if capture then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','pace_'..ctx.run..'_'..label,w,height) end
    end
    local function milestone(label)
        if not captured[label] then captured[label]=true;queued=label end
    end
    local function choose(s,id)
        if pending~=s.reward_id then pending,seen_at=s.reward_id,control end
        if visit and visit.choice_gate and not visit.choice_gate(s,id,control-seen_at) then return end
        local show_ticks=campaign and count==1 and s.kind=='attune' and 26 or 12
        if clicked==pending or control-seen_at<show_ticks then return end
        local best,score=nil,-1
        local priorities={SP_003=100,SP_013=85,SP_007=84,AU_007=100,UG_006=70,UG_008=65}
        if visit and visit.offer then visit.offer(s,priorities) end
        priorities.EL_1=s.node==7 and 100 or 50
        priorities.EL_4=s.node==14 and 100 or 50
        for i,card in ipairs(s.choices) do
            local weight=priorities[card.id] or 0
            if weight>score then best,score=i,weight end
        end
        if best then
            milestone(s.kind=='attune' and 'attune'..s.node or s.kind=='event' and 'imprint' or 'upgrade')
            if ctx.choice_view.test_native_click(best) then
                clicked=pending
                ctx.record('PACE_CHOICE',('seat=%d reward=%s batch=%s kind=%s option=%s'):format(id,s.reward_id,s.batch_id,s.kind,s.choices[best].id))
            end
        end
    end
    local function steer(tick,x,y,mobs,warnings,shots)
        local gx,gy=table.unpack(patrol[way])
        if length(gx-x,gy-y)<280 then way=way%#patrol+1;gx,gy=table.unpack(patrol[way]) end
        mode='patrol'
        local best=math.huge
        for _,orb in ipairs(ctx.growth.orbs()) do
            local d=length(orb.x-x,orb.y-y)
            if d<best then gx,gy,best,mode=orb.x,orb.y,d,'pickup' end
        end
        local event=ctx.seal.state()
        if event.phase=='active' then
            local dmin=math.huge
            for _,target in ipairs(event.targets) do
                if target.actor then
                    local d=length(target.x-x,target.y-y)
                    if d<dmin then gx,gy,dmin,mode=target.x,target.y,d,'seal' end
                end
            end
        end
        -- Cross one occupied early lane to observe the cost of an aggressive pickup.
        -- The crawler still has to close, attack, and resolve its normal damage event.
        if tick>=30 and tick<=480 and not took_hit then
            local nearest
            for _,m in ipairs(mobs) do if not nearest or m.d<nearest.d then nearest=m end end
            if nearest then mode='crossing';h.unit:move_to_pos(ctx.point(nearest.x,nearest.y));return end
        end
        if mode~='seal' and warnings+shots==0 and tick%1300>=600 and tick%1300<680 then
            local safe=true
            for _,m in ipairs(mobs) do if m.d<410 then safe=false;break end end
            if safe then mode='hold';h.unit:stop();return end
        end
        local target_dist=length(gx-x,gy-y)
        local best_score,bx,by=-math.huge,nil,nil
        local lanes=ctx.enemies.visible_lanes()
        local dist=math.min(235,math.max(#lanes>0 and 150 or 75,target_dist))
        for _,dir in ipairs(directions) do
            local nx,ny=x+dir[1]*dist,y+dir[2]*dist
            if ctx.layout.contains(nx,ny,72) and h.unit:can_walk_to(ctx.point(x,y),ctx.point(nx,ny)) then
                local score=target_dist-length(gx-nx,gy-ny)
                -- React to the direction already painted on the ground (or the
                -- visible flying shot), using ordinary move orders between observations.
                local stride=math.min(100,dist)
                local px,py=x+dir[1]*stride,y+dir[2]*stride
                for _,lane in ipairs(lanes) do
                    local vx,vy=px-lane.x,py-lane.y
                    local along=vx*lane.dx+vy*lane.dy
                    if along>=-48 and along<=lane.span+48 then
                        local clearance=math.abs(vx*lane.dy-vy*lane.dx)
                        score=score-math.max(0,135-clearance)*11
                    end
                end
                for _,rock in ipairs(ctx.layout.obstacles) do
                    local clearance=length(nx-rock.x,ny-rock.y)-rock.radius
                    if clearance<130 then score=score-(130-clearance)*6 end
                end
                for _,m in ipairs(mobs) do
                    local projected=length(nx-m.x,ny-m.y)
                    if m.kind=='EN_001' and m.d<570 then
                        score=score-math.max(0,315-projected)*3.2
                        if m.d<225 then score=score+math.min(projected-m.d,120)*1.8 end
                    elseif (m.kind=='EN_005' or m.kind=='EN_012') and m.d<1150 and warnings+shots>0 then
                        local sideways=math.abs((x-m.x)*dir[2]-(y-m.y)*dir[1])/math.max(1,m.d)
                        score=score+sideways*135
                    end
                end
                if score>best_score then best_score,bx,by=score,nx,ny end
            end
        end
        if bx then h.unit:move_to_pos(ctx.point(bx,by)) end
    end
    local function escort()
        if count<2 then return end
        local leader,ghost
        for id=1,count do
            local a=ctx.combat.hero(id)
            if a.ghost_unit and not ghost then ghost=a.ghost_unit end
            if not leader and ctx.combat.alive(a) then leader=a end
        end
        if not leader then return end
        local x,y=point_of(leader)
        local offsets={{0,0},{-220,420},{-250,-440},{350,-270}}
        for id=1,count do
            local a=ctx.combat.hero(id)
            if ctx.combat.alive(a) then
                if ghost and ctx.rescue.state().remaining>0 then
                    local p=ghost:get_point()
                    if a.unit:get_point():get_distance_with(p)>95 then a.unit:move_to_pos(p) else a.unit:stop() end
                elseif a~=leader then
                    local offset=offsets[id]
                    local dest=ctx.point(x+offset[1],y+offset[2])
                    if a.unit:can_walk_to(a.unit:get_point(),dest) then a.unit:move_to_pos(dest) end
                elseif a.id~=1 then
                    local orb=ctx.growth.orbs()[1]
                    local p=orb and ctx.point(orb.x,orb.y) or ctx.point(0,0)
                    for _,m in ipairs(ctx.seal.state().targets) do if m.actor then p=ctx.point(m.x,m.y);break end end
                    a.unit:move_to_pos(p)
                end
            end
        end
    end
    local speed=visit and visit.speed or (campaign and 4 or 2)
    ctx.record('PACE_RUN',('profile=%s players=%d policy=survey2 speed=%d'):format(ctx.pace_profile,count,speed))
    y3.game.set_game_speed(speed)
    while ctx.training.phase()=='battle' do
        if visit and visit.done and visit.done() then return end
        control=control+1
        local tick=ctx.tick()
        if queued and control%10~=0 then
            screenshot(queued,1280,720); queued=nil
        end
        if capture and control%10==0 then
            frame=frame+1;screenshot(('f%05d'):format(frame),640,360)
            ctx.record('PACE_FRAME',('frame=%d control=%d battle=%d phase=%s'):format(frame,control,tick,ctx.growth.paused() and 'choice' or 'battle'))
        end
        if ctx.growth.paused() then
            y3.player.with_local(function(viewer)
                local id=viewer:get_id()
                local s=ctx.growth.choice_state(id)
                if s.active and not s.submitted then choose(s,id) end
            end)
        elseif visit and visit.steer_party then
            if tick~=last_battle and tick%6==1 then visit.steer_party(tick) end
            last_battle=tick
        elseif ctx.combat.alive(h) and tick~=last_battle then
            last_battle=tick
            if tick-last_order>=9 or tick//20~=last_sample then
                if h.unit:get_hp()<99 then took_hit=true end
                local x,y=point_of(h)
                local mobs,ranged=nearby(ctx,x,y)
                local warnings,shots=ctx.enemies.ranged_counts()
                if tick-last_order>=9 then steer(tick,x,y,mobs,warnings,shots);last_order=tick end
                if tick//20~=last_sample then
                    last_sample=tick//20
                    local state=ctx.growth.state()
                    ctx.record('PACE_SAMPLE',('player=1 x=%.2f y=%.2f hp=%.2f alive=1 mode=%s moving=%d enemies=%d ranged=%d warnings=%d projectiles=%d level=%d xp=%d total=%d native_level=%d native_xp=%d max_hp=%.2f')
                        :format(x,y,h.unit:get_hp(),mode,h.unit:is_moving() and 1 or 0,#mobs,ranged,warnings,shots,state.level,state.xp,state.total,h.unit:get_level(),h.unit:get_exp(),h.unit:get_attr('最大生命')))
                    if capture or visit and visit.measure_screen then
                        y3.player.with_local(function()
                            local w,hg=y3.ui.get_window_width(),y3.ui.get_window_height()
                            local inside=0
                            for _,mob in ipairs(mobs) do
                                local pt=mob.unit:get_point()
                                local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(pt.handle))
                                local sx,sy=screen:get_x(),screen:get_y()
                                if sx>=0 and sx<w and sy>=0 and sy<hg then inside=inside+1 end
                            end
                            ctx.record('PACE_SCREEN',('total=%d projected=%d width=%d height=%d'):format(#mobs,inside,w,hg))
                        end)
                    end
                end
            end
            if tick==3020 then milestone('seal') end
        end
        if count>1 and not (visit and visit.steer_party) and not ctx.growth.paused() and tick%12==0 then escort() end
        wait(1)
    end
    if visit and visit.allow_defeat and ctx.training.phase()~='boss' then return end
    check('natural_eight_minutes',ctx.training.phase()=='boss' and ctx.tick()==9600)
    if campaign then return end
    wait(12)
    screenshot('finish',1280,720)
    for j=1,3 do
        wait(10);control=control+10
        if capture then
            frame=frame+1;screenshot(('f%05d'):format(frame),640,360)
            ctx.record('PACE_FRAME',('frame=%d control=%d battle=%d phase=%s'):format(frame,control,ctx.tick(),ctx.training.phase()))
        end
    end
    check('native_level_stays_one',h.unit:is_exist() and h.unit:get_level()==1 and h.unit:get_exp()==0)
    ctx.record('PACE_FINISH',('phase=%s battle=%d frames=%d'):format(ctx.training.phase(),ctx.tick(),frame))
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'PACE',740,function(wait,await,check,owners)
        owners('prepare',function() return #ctx.roster()==ctx.expected_players and ctx.round_view.inspect().visible end)
        wait(5)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,95,'expedition battle')
        if ctx.expected_players==1 then
            Check.survey(ctx,wait,check,false)
            return
        end
        require('mifa_road_check').run(ctx,wait,await,check)
        ctx.enemies.set_spawning(true)
        require('mifa_expedition_scale_check').run(ctx,wait,await,check)
        ctx.record('PACE_FINISH','phase=scale players=4')
    end)
end
return Check
