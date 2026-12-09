-- T15-02. Two or four real seats use identical per-seat builds and the production director.
local Check={}
local Build=require 'mifa_spell_build'

local function put(hero,p)
    hero.unit:stop()
    hero.unit:set_point(p,false)
end
local function capture(ctx,label)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(viewer)
        local id=viewer:get_id()
        local file=('overlap_%s_p%d_%s'):format(ctx.run,id,label)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
        ctx.record('OVERLAP_CAPTURE',('phase=%s seat=%d file=%s.png counter_ns=%s')
            :format(label,id,file,tostring(python.debug_ns_timestamp())))
    end)
end

function Check.start(ctx)
    local phase
    local natural_kills,paid_flights,attracts=0,0,{}
    local treatment=arg.lua_mifa_horde_precondition
    assert(not treatment or ctx.expected_players==4 and (treatment=='live' or treatment=='empty'))
    local stop_perf
    local function install_counter()
        stop_perf=require('mifa_perf_check').start(ctx,function()
            if not ctx.growth.paused() then return phase end
        end)
    end
    if not treatment then install_counter() end
    require('mifa_native_scenario').start(ctx,'OVERLAP',270,function(wait,await,check,owners)
        local c,g=ctx.combat,ctx.growth
        local count=ctx.expected_players
        y3.game.set_game_speed(1)
        owners('ready',function() return #ctx.roster()==count and ctx.round_view.inspect().visible end)
        if arg.lua_mifa_ghost_outline_probe=='yes' then
            require('mifa_ghost_outline_probe').camp(ctx,wait)
        end
        if treatment then ctx.enemies.set_spawning(false) end
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'enter ordinary expedition')
        local heroes
        local function build_party()
            heroes=c.heroes()
            check('native_roster',#heroes==count and (count==2 or count==4))
            c.set_autocast(false)
            for _,h in ipairs(heroes) do
                for _,spell in ipairs({'SP_007','SP_013'}) do
                    local level=spell=='SP_013' and 7 or 1
                    while c.spell_stats(h,spell).spell_level<level do assert(c.apply_upgrade(h,spell)) end
                end
                local elem=h.id%2==1 and 'EL_1' or 'EL_4'
                assert(Build.attune(h.build,'SP_013',7,elem))
                ctx.record('OVERLAP_BUILD',('seat=%d orb=%d mark=%d vortex=%d element=%s max_hp=%.2f')
                    :format(h.id,c.spell_stats(h,'SP_003').spell_level,c.spell_stats(h,'SP_007').spell_level,
                        c.spell_stats(h,'SP_013').spell_level,elem,h.unit:get_attr('最大生命')))
            end
        end
        build_party()
        local function begin(label)
            phase=label
            if ctx.frame_profile then ctx.frame_profile.phase(label) end
            ctx.record('OVERLAP_BEGIN',('phase=%s seats=%d counter_ns=%s')
                :format(label,count,tostring(python.debug_ns_timestamp())))
        end
        local function finish()
            ctx.record('OVERLAP_FINISH',('phase=%s seats=%d counter_ns=%s')
                :format(phase,count,tostring(python.debug_ns_timestamp())))
            local label=phase
            phase=nil
            if ctx.frame_profile then ctx.frame_profile.phase(nil) end
            capture(ctx,label)
            wait(8)
        end
        -- Native touch can arrive before the newly shown panel is ready to dispatch.
        -- Keep the offer visible, then retry only while the owner lacks a receipt.
        local reward,visible_frames=nil,0
        local function cards()
            if not g.paused() then return end
            y3.player.with_local(function(viewer)
                local s=g.choice_state(viewer:get_id())
                if not s.active or s.submitted then return end
                if reward~=s.reward_id then reward,visible_frames=s.reward_id,0 end
                visible_frames=visible_frames+1
                if visible_frames>=12 and (visible_frames-12)%20==0 then ctx.choice_view.test_native_click(1) end
            end)
        end
        local function advance(n,on_step,done)
            local start=ctx.tick()
            local next_step=start
            for _=1,n+1200 do
                cards()
                if not g.paused() and (ctx.tick()>=start+n or done and done()) then return end
                if not g.paused() and on_step and ctx.tick()>=next_step then
                    on_step(ctx.tick()-start)
                    next_step=ctx.tick()+8
                end
                assert(ctx.training.phase()=='battle' or ctx.training.phase()=='boss','unexpected end of combat')
                wait(1)
            end
            error('ordinary combat time stalled')
        end
        -- Look along native walkable paths and visible firing lines before committing to the next move.
        local function kite(elapsed)
            local enemies=ctx.enemies.targets()
            local lanes=ctx.enemies.visible_lanes()
            for id,h in ipairs(heroes) do
                if c.alive(h) then
                    local pos=h.unit:get_point()
                    local x,y=pos:get_x(),pos:get_y()
                    local angle=math.atan(y,x)+.65
                    if x*x+y*y<300^2 then angle=(id-1)*2*math.pi/count end
                    local gx,gy=1150*math.cos(angle),1150*math.sin(angle)
                    if id==1 then
                        local best=420
                        for _,orb in ipairs(g.orbs()) do
                            local p=ctx.point(orb.x,orb.y)
                            local distance=p:get_distance_with(pos)
                            if not orb.collector and distance<best then gx,gy,best=orb.x,orb.y,distance end
                        end
                    end
                    local nearby={}
                    for _,mob in ipairs(enemies) do
                        local mp=mob.unit:get_point()
                        if mp:get_distance_with(pos)<680 then nearby[#nearby+1]={mp:get_x(),mp:get_y()} end
                    end
                    local best,preferred=-math.huge,nil
                    for j=0,15 do
                        local dx,dy=math.cos(j*math.pi/8),math.sin(j*math.pi/8)
                        local nx,ny=x+250*dx,y+250*dy
                        local dest=ctx.point(nx,ny)
                        if ctx.layout.contains(nx,ny,72) and h.unit:can_walk_to(pos,dest) then
                            local score=-math.sqrt((gx-nx)^2+(gy-ny)^2)
                            for _,m in ipairs(nearby) do
                                local near=math.sqrt((x+85*dx-m[1])^2+(y+85*dy-m[2])^2)
                                local final=math.sqrt((nx-m[1])^2+(ny-m[2])^2)
                                score=score-4*math.max(0,300-near)-3*math.max(0,360-final)
                            end
                            for _,line in ipairs(lanes) do
                                local vx,vy=x+100*dx-line.x,y+100*dy-line.y
                                local along=vx*line.dx+vy*line.dy
                                if along>=-48 and along<=line.span+48 then
                                    score=score-10*math.max(0,135-math.abs(vx*line.dy-vy*line.dx))
                                end
                            end
                            if score>best then best,preferred=score,dest end
                        end
                    end
                    if preferred then h.unit:move_to_pos(preferred) end
                end
            end
        end
        local victim
        local function run_horde(rehearsal)
            for _,a in ipairs(ctx.enemies.targets()) do c.remove(a,'overlap_before_late_clock') end
            ctx.seek_overlap(7199)
            if not rehearsal then begin('horde') end
            advance(120,kite)
            local flock=ctx.enemies.targets()
            check('ordinary_crowd_present',#flock>=8)
            -- Pick a clear cast ray near the real crowd. No ordinary actor is repositioned.
            local best,site=-1,nil
            for _,xy in ipairs({{0,0},{330,0},{-330,0},{0,330},{0,-330},{520,320},{-500,320},{340,-500}}) do
                local candidate=ctx.point(xy[1],xy[2])
                local clearance=math.huge
                for _,a in ipairs(flock) do clearance=math.min(clearance,candidate:get_distance_with(a.unit:get_point())) end
                if clearance>=245 and clearance<=550 then site=candidate;break end
                if clearance>best then best,site=clearance,candidate end
            end
            -- A durable stationary witness lets every seat hit the same unit before it dies.
            -- Its id is excluded from director births, ordinary population and XP receipts.
            local witness=assert(ctx.enemies.spawn(site:get_x(),site:get_y(),{kind='EN_001',hp=9000,fixture=true,stationary=true}))
            local center=witness.unit:get_point()
            for id,h in ipairs(heroes) do
                local angle=(id-1)*360/count
                put(h,center:get_point_offset_vector(angle,160))
                h.unit:set_facing(angle,0)
            end
            ctx.record('OVERLAP_CONFIG',('seats=%d speed=1 director=production hp=native witness=%d witness_hp=9000 card_visible_ticks=12 measure_active=1')
                :format(count,witness.id))
            -- The mark lands 160 cm behind its caster. The ring makes its center
            -- coincide with the vortex center and the orb's intended point of impact.
            ctx.record('OVERLAP_WAVE',('target=%d x=%.2f y=%.2f ordinary_alive=%d')
                :format(witness.id,center:get_x(),center:get_y(),#flock))
            for _,h in ipairs(heroes) do
                assert(c.cast_spell(h,'SP_007'))
                assert(c.cast_spell(h,'SP_013',witness))
                assert(c.cast(h,witness))
            end
            advance(35,kite)
            local states=c.elements.state(witness)
            check('shared_target_burning_slowed',#states.burns>0 and #states.slows>0)
            c.remove(witness,'overlap_witness_complete')
            c.set_autocast(true)
            if rehearsal then
                advance(85,kite)
                return
            end
            advance(480,kite,function()
                return natural_kills>=3 and paid_flights>=1 and ctx.tick()-7199>=220
            end)
            check('shared_experience',g.state().total>0 and paid_flights>0 and natural_kills>=3)
            for _,h in ipairs(heroes) do if h.ghost_unit then victim=h;break end end
            finish()
        end
        if treatment then
            require('mifa_horde_precondition').run(ctx,treatment,run_horde,advance,kite,wait,await,owners,install_counter)
            reward,visible_frames=nil,0
            natural_kills,paid_flights,attracts=0,0,{}
            build_party()
        end
        run_horde(false)
        -- The intentional native down is the rescue trigger. The real surviving
        -- heroes must occupy its ring for the normal 60 ticks to earn the revive.
        while g.paused() do cards();wait(1) end
        begin('rescue')
        for _,h in ipairs(heroes) do if h.ghost_unit then victim=h;break end end
        local natural=victim~=nil
        victim=victim or heroes[count]
        ctx.record('OVERLAP_RESCUE_SETUP',('player=%d trigger=%s'):format(victim.id,natural and 'existing_down' or 'native_kill'))
        if not natural then
            local safe=ctx.point(1200,850)
            for id,h in ipairs(heroes) do put(h,safe:get_point_offset_vector((id-1)*360/count,100)) end
            local killer=assert(ctx.enemies.targets()[1],'missing director enemy for rescue')
            victim.unit:kill_by(killer.unit)
        end
        await(function() return victim.ghost_unit~=nil end,20,'native ghost')
        local ghost=victim.ghost_unit:get_point()
        for id,h in ipairs(heroes) do
            if c.alive(h) then h.unit:move_to_pos(ghost:get_point_offset_vector((id-1)*360/count,90)) end
        end
        advance(300,nil,function() return c.alive(victim) and ctx.rescue.state().remaining==1 end)
        check('rescue_spent_one',c.alive(victim) and not victim.ghost and ctx.rescue.state().remaining==1)
        advance(55,kite)
        finish()

        -- Skip only the unmeasured intervening field clock. Production handoff and
        -- phase changes still require the ordinary battle step and actual native hits.
        while g.paused() do cards();wait(1) end
        ctx.seek_overlap(9599)
        begin('boss')
        for _=1,250 do
            cards()
            if ctx.training.phase()=='boss' then break end
            wait(1)
        end
        local bs=ctx.boss.state()
        check('native_phase_one',bs.active and bs.phase==1)
        local boss=bs.actor
        local bp=boss.unit:get_point()
        for id,h in ipairs(heroes) do put(h,bp:get_point_offset_vector((id-1)*360/count,530)) end
        local phase_two_at
        local phase_two_observation=arg.lua_mifa_delay_five_way=='yes' and 92 or 60
        for frame=1,1800 do
            if frame%8==1 then
                local origin=boss.unit:get_point()
                for _,h in ipairs(heroes) do
                    if c.alive(h) then
                        local a=origin:get_angle_with(h.unit:get_point())
                        h.unit:move_to_pos(origin:get_point_offset_vector(a+30,535))
                    end
                end
            end
            if ctx.boss.state().phase>=2 and not phase_two_at then phase_two_at=frame end
            if phase_two_at and frame-phase_two_at>=phase_two_observation and frame>=220 then break end
            assert(ctx.training.phase()=='boss','unexpected boss exit')
            wait(1)
        end
        check('native_phase_two_under_damage',phase_two_at~=nil)
        finish()
        stop_perf()
        if ctx.frame_profile then ctx.frame_profile.flush() end
    end)
    return function(kind,detail)
        if phase=='horde' then
            if kind=='UNIT_DIED' and detail:find('team=enemy',1,true) then natural_kills=natural_kills+1
            elseif kind=='XP_ATTRACT' then attracts[detail:match('id=(%S+)')]=ctx.tick()
            elseif kind=='XP_TEAM' then
                local start=attracts[detail:match('id=(%S+)')]
                if start and ctx.tick()>start then paid_flights=paid_flights+1 end
            end
        end
        if phase and kind=='CHOICE_WORLD' then
            local paused=assert(detail:match('paused=(%d)'))
            ctx.record('OVERLAP_MODAL',('phase=%s paused=%s counter_ns=%s')
                :format(phase,paused,tostring(python.debug_ns_timestamp())))
        end
    end
end
return Check
