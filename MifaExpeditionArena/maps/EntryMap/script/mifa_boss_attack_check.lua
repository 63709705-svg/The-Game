-- Native one-seat edge scenario. The director, attack clock, Y3 HP and the damage ledger stay live.
local Check={}
function Check.run(ctx,wait,await,check)
    local c,b=ctx.combat,ctx.boss
    local h,a=assert(c.hero(1)),assert(b.state().actor)
    assert(ctx.expected_players==1 and b.state().phase==1)
    c.set_autocast(false)
    local function point(actor)
        local p=actor.unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function place(x,y)
        h.unit:stop()
        h.unit:set_point(ctx.point(x,y),false)
    end
    local function aim()
        local x,y=point(a)
        place(x-540,y)
    end
    local function current(list,key)
        for _,s in ipairs(b.state().attacks[list]) do
            if s.key==key then return s end
        end
    end
    local function warning(kind,previous)
        local found
        await(function()
            local group={}
            for _,s in ipairs(b.state().attacks.warnings) do
                if s.kind==kind and s.group~=(previous or -1) then group[#group+1]=s end
            end
            found=group[(#group+1)//2]
            return found and found.span>=(kind=='barrage' and 450 or 100)
        end,260,'no native '..kind..' warning')
        return found
    end
    local function probe(w,mode,side)
        local distance=365
        place(w.ox+w.dx*distance-w.dy*side,w.oy+w.dy*distance+w.dx*side)
        local x,y=point(h)
        local offset=(y-w.oy)*w.dx-(x-w.ox)*w.dy
        ctx.record('BOSS_EDGE_PROBE',('mode=%s key=%s player=1 x=%.3f y=%.3f ox=%.3f oy=%.3f dx=%.7f dy=%.7f offset=%.3f radius=%d hp=%.2f')
            :format(mode,w.key,x,y,w.ox,w.oy,w.dx,w.dy,offset,w.radius,h.unit:get_hp()))
        return offset
    end
    local function grab(label,group)
        if arg.lua_mifa_capture~='yes' then return end
        y3.player.with_local(function()
            if group then
                local function project(x,y)
                    local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
                    return screen:get_x(),screen:get_y()
                end
                local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
                for _,s in ipairs(b.state().attacks.warnings) do
                    if s.group==group and s.kind=='barrage' then
                        local points={}
                        for _,side in ipairs({0,1,-1}) do
                            local x,y=s.x-side*s.dy*s.radius,s.y+side*s.dx*s.radius
                            local x1,y1=project(x,y)
                            local x2,y2=project(x+s.dx*s.span,y+s.dy*s.span)
                            points[#points+1]=('%.3f,%.3f,%.3f,%.3f'):format(x1,y1,x2,y2)
                        end
                        ctx.record('BOSS_EDGE_PIXELS',('label=%s lane=%d group=%d warned=%d fire_at=%d width=%d height=%d points=%s')
                            :format(label,s.id,s.group,s.warned,s.fire_at,width,height,table.concat(points,'|')))
                    end
                end
            end
            local requested_ns=python.debug_ns_timestamp()
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','boss_'..ctx.run..'_'..label,1280,720)
            ctx.record('BOSS_EDGE_CAPTURE',('label=%s counter_ns=%s'):format(label,tostring(requested_ns)))
        end)
    end
    aim()
    local inside=warning('barrage')
    local hp=h.unit:get_hp()
    local inner=probe(inside,'inside',inside.radius-3)
    grab('barrage',inside.group)
    if arg.lua_mifa_capture=='yes' then
        wait(14)
        grab('barrage_held',inside.group)
    end
    await(function()return h.unit:get_hp()<hp end,75,'barrage missed inner edge')
    check('boss_barrage_inner_edge',inner>inside.radius-7 and inner<=inside.radius and hp-h.unit:get_hp()==inside.damage)
    aim()
    local outside=warning('barrage',inside.group)
    hp=h.unit:get_hp()
    local outer=probe(outside,'outside',outside.radius+6)
    if arg.lua_mifa_capture=='yes' then
        -- The first volley keeps its two historical captures. A separate volley
        -- samples the animated wings early and late without changing the actor.
        wait(3)
        grab('barrage_outside_early',outside.group)
        wait(17)
        grab('barrage_outside_late',outside.group)
    end
    await(function()return ctx.tick()>=outside.fire_at+15 end,80,'outside edge')
    local kept=current('shots',outside.key)
    check('boss_barrage_outer_edge',outer>outside.radius and outer<outside.radius+11 and hp==h.unit:get_hp() and kept~=nil)
    ctx.record('BOSS_FIXTURE_HP',('reason=phase2_transition target=%d before=%.2f after=%d old_key=%s')
        :format(a.id,a.unit:get_hp(),math.floor(b.state().max_hp*.62),outside.key))
    a.unit:set_hp(math.floor(b.state().max_hp*.62))
    await(function()return b.state().phase==2 end,4,'2nd phase')
    local moved=current('shots',outside.key)
    check('boss_fired_barrage_survives_phase',moved and (moved.x-kept.x)^2+(moved.y-kept.y)^2>1)
    aim()
    local lock=warning('tracking')
    local function pause_probe(tag,item,list,selection)
        local t=ctx.tick()
        if selection then
            local build=require 'mifa_spell_build'
            local level=build.spell_level(h.build,'SP_003')
            assert(level>0 and level<7,'edge fixture must start below attunement')
            for _=level+1,7 do
                local ok,change=c.apply_upgrade(h,'SP_003')
                assert(ok)
                ctx.growth.on_spell_level(1,'SP_003',change.before,change.after)
            end
            ctx.growth.activate_pending()
            await(function() return ctx.growth.paused() and ctx.choice_view.inspect().visible and b.state().attacks.paused end,
                12,'native attunement did not freeze boss')
        else ctx.set_test_pause(true) end
        wait(9)
        if tag=='warning' then grab('tracking') end
        local same=current(list,item.key)
        local ok=same and same.x==item.x and same.y==item.y and same.fire_at==item.fire_at and
            same.expires==item.expires and t==ctx.tick() and b.state().attacks.paused
        ctx.record('BOSS_PAUSE_PROBE',('point=%s origin=%s key=%s start=%d finish=%d x=%.3f y=%.3f after_x=%.3f after_y=%.3f fire_at=%d')
            :format(tag,selection and 'attune' or 'fixture',item.key,t,ctx.tick(),item.x,item.y,same and same.x or 0,same and same.y or 0,item.fire_at))
        if selection then
            await(function()return ctx.choice_view.test_native_click(1) end,25,'native attune button')
            await(function()return not ctx.growth.paused() and not b.state().attacks.paused end,55,'native selection did not resume boss')
        else ctx.set_test_pause(false) end
        check('boss_freeze_'..tag,ok)
    end
    pause_probe('warning',lock,'warnings')
    await(function()return current('shots',lock.key)~=nil end,50,'tracking emission')
    local fly=current('shots',lock.key)
    pause_probe('projectile',fly,'shots',true)
    local x,y=point(a)
    place(x-520,y+320)
    await(function()
        local s=current('shots',lock.key)
        return s and math.abs(s.dx*fly.dy-s.dy*fly.dx)>.05
    end,24,'tracking failed to turn after resume')
    local turned=current('shots',lock.key)
    ctx.record('BOSS_TRACK_PROBE',('key=%s player=1 life=%d x=%.3f y=%.3f dx=%.7f dy=%.7f')
        :format(turned.key,h.life,turned.x,turned.y,turned.dx,turned.dy))
    local life=h.life
    h.unit:kill_by(a.unit)
    assert(h.death_recorded and c.revive(h,ctx.point(x-520,y+320)),'same-tick native reborn')
    await(function()return not current('shots',lock.key) end,3,'tracking retained a previous life')
    check('boss_tracking_stops_at_new_life',c.alive(h) and h.life>life and b.state().phase==2 and b.state().active)
    ctx.record('BOSS_ATTACK_CHECK_END',('player=1 old_life=%d life=%d stage=2 hp=%.2f'):format(life,h.life,h.unit:get_hp()))
end
return Check
