-- Temporary native probe. In a solo run the outside/inside controls use separate pulses.
local Check={}
function Check.start(ctx)
    local masks,hits,ends,immune={},{},{},{}
    local function capture(label,warning)
        y3.player.with_local(function(p)
            local file=('frost_%s_p%d_%s'):format(ctx.run,p:get_id(),label)
            if warning then
                local w=warning
                local kind=w.kind or 'whirl'
                local points={}
                local function add(x,y)
                    local pixel=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
                    points[#points+1]=('%.2f,%.2f'):format(pixel:get_x(),pixel:get_y())
                end
                if kind=='tongue' then
                    for _,side in ipairs({-82,82}) do
                        local x,y=w.x-w.dy*side,w.y+w.dx*side
                        add(x,y);add(x+w.dx*w.span,y+w.dy*w.span)
                    end
                else
                    for index=0,31 do
                        local a=index*math.pi/16
                        add(w.x+165*math.cos(a),w.y+165*math.sin(a))
                    end
                end
                ctx.record('FROST_MECH_PROJECTION',('label=%s viewer=%d kind=%s group=%d offset=%d width=%d height=%d points=%s')
                    :format(label,p:get_id(),kind,w.group,ctx.tick()-(w.warned or w.start),y3.ui.get_window_width(),y3.ui.get_window_height(),table.concat(points,'|')))
                local segments={}
                for _,line in ipairs(w.hud_lines or {}) do
                    segments[#segments+1]=('%.2f,%.2f,%.2f,%.2f'):format(line[1],line[2],line[3],line[4])
                end
                ctx.record('FROST_MECH_HUD',('label=%s group=%d count=%d segments=%s'):format(label,w.group,#segments,table.concat(segments,'|')))
            end
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',file,1280,720)
            ctx.record('FROST_MECH_CAPTURE',('label=%s viewer=%d file=%s.png'):format(label,p:get_id(),file))
        end)
    end
    require('mifa_native_scenario').start(ctx,'FROST',380,function(wait,await,check,owners)
        local c,b,g,f=ctx.combat,ctx.boss,ctx.growth,ctx.frost
        owners('camp_ready',function() return #ctx.roster()==ctx.expected_players and ctx.training.phase()=='prepare' and ctx.account.ready() and ctx.round_view.inspect().visible end)
        wait(16);capture('camp');wait(15)
        owners('start',function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function() return ctx.training.phase()=='battle' end,100,'departure')
        local h1,h2=c.hero(1),c.hero(2)
        local comparison=h2 or h1
        c.set_autocast(false);ctx.enemies.set_ai(false);ctx.enemies.set_spawning(false)
        for _,e in ipairs(c.enemies()) do c.remove(e,'mechanism_fixture') end
        local function put(h,x,y) h.unit:stop();h.unit:set_point(ctx.point(x,y),false) end
        local function pos(h) local p=h.unit:get_point();return p:get_x(),p:get_y() end
        local function clock(t) await(function() return ctx.tick()>=t end,260,'battle clock') end
        local failures={}
        local function verify(name,ok,detail)
            ctx.record('FROST_MECH_CHECK',('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
            if not ok then failures[#failures+1]=name end
        end
        local function fill(h) h.unit:set_hp(h.unit:get_attr('最大生命')) end
        local bush=ctx.layout.thorns[1]
        local speed=h1.unit:get_attr('移动速度')
        local base=h1.unit:get_attr('移动速度','基础')
        local function trample(n,pct)
            await(function() return f.state().thorns[bush.id]>=n end,12,'thorn entry')
            local actual=h1.unit:get_attr('移动速度')
            verify('thorn_'..n,f.state().thorns[bush.id]==n and math.abs(actual-(speed-base*pct/100))<1,
                ('entries=%d base=%.2f original=%.2f actual=%.2f pct=%d'):format(n,base,speed,actual,pct))
        end
        put(h1,bush.x,bush.y); trample(1,35)
        if not h2 then put(h1,bush.x+360,bush.y);wait(2) end
        for i,pct in ipairs({22,10,0}) do
            put(comparison,bush.x+90,bush.y);trample(i+1,pct)
            if i==1 then capture('field') end
            put(comparison,bush.x+360,bush.y);wait(2)
        end
        verify('bush_disappears',f.state().view.bushes==#ctx.layout.thorns-1)
        local ice=ctx.layout.ice[1]
        put(h1,ice.x,ice.y);wait(12)
        capture('ice_standing');wait(12)
        local function key(down)
            y3.player.with_local(function(p) if p:get_id()==1 then ctx.set_local_key('D',down,'injected') end end)
        end
        key(true)
        await(function() return masks[1]==8 end,30,'P1 real synchronized D press')
        wait(6)
        local r=f.state().players[1]
        local on=math.sqrt(r.vx^2+r.vy^2)
        key(false)
        await(function()return masks[1]==0 end,30,'P1 real synchronized release')
        local x,y=pos(h1)
        local before_release=math.sqrt(r.vx^2+r.vy^2)
        wait(3)
        local xx,yy=pos(h1);local tail=math.sqrt((x-xx)^2+(y-yy)^2)
        local after_release=math.sqrt(r.vx^2+r.vy^2)
        verify('ice_keyboard_press_release',r.ice==ice.id and on>.2 and tail>.1 and after_release<before_release,
            ('ice=%s key_mask=%s press_v=%.3f release_v=%.3f after3_v=%.3f drift_cm=%.3f'):format(tostring(r.ice),tostring(masks[1]),on,before_release,after_release,tail))
        capture('ice_release');wait(12)
        put(h1,0,0);wait(3)
        verify('ice_exit_clears_velocity',not r.ice and r.vx==0 and r.vy==0)
        local spring=ctx.layout.springs[1]
        local mob
        for _,p in ipairs(ctx.layout.enemy_spawn_points) do
            mob=ctx.enemies.spawn(p.x,p.y,{kind='EN_001',hp=200,stationary=true,fixture=true})
            if mob then break end
        end
        assert(mob,'native spring target')
        await(function() return f.state().springs[spring.id].warning~=nil end,185,'spring warning')
        local due=f.state().springs[spring.id].warning
        clock(due-2)
        put(h1,spring.x+spring.radius,spring.y)
        if h2 then put(h2,spring.x,spring.y+spring.radius+1);fill(h2) end
        put(mob,spring.x-40,spring.y);fill(h1)
        local p1hp,p2hp,mhp=h1.unit:get_hp(),comparison.unit:get_hp(),mob.unit:get_hp()
        local x1,y1=pos(h1);local x2,y2=pos(comparison)
        clock(due)
        local a1,b1=pos(h1)
        local d1=math.sqrt((a1-x1)^2+(b1-y1)^2)
        verify('spring_inside_player_and_enemy',math.abs(p1hp-h1.unit:get_hp()-h1.unit:get_attr('最大生命')*.12)<.1
            and math.abs(mhp-mob.unit:get_hp()-mob.unit:get_attr('最大生命')*.12)<.1 and math.abs(d1-170)<2,
            ('at=%d radius=%d P1=%.2f_to_%.2f push=%.2f enemy=%.2f_to_%.2f'):format(ctx.tick(),spring.radius,p1hp,h1.unit:get_hp(),d1,mhp,mob.unit:get_hp()))
        if not h2 then
            await(function() return f.state().springs[spring.id].warning~=nil end,180,'next spring pulse')
            local outside_due=f.state().springs[spring.id].warning
            clock(outside_due-2);put(h1,spring.x,spring.y+spring.radius+1);fill(h1)
            p2hp=h1.unit:get_hp();x2,y2=pos(h1);clock(outside_due)
        end
        local a2,b2=pos(comparison)
        local d2=math.sqrt((a2-x2)^2+(b2-y2)^2)
        verify('spring_one_cm_outside',p2hp==comparison.unit:get_hp() and d2<.1,
            ('seat=%d before=%.2f after=%.2f push=%.3f'):format(comparison.id,p2hp,comparison.unit:get_hp(),d2))
        capture('spring_boundary');wait(15)
        ctx.seek_frost_boss()
        await(function() return ctx.training.phase()=='boss' and b.state().active end,30,'BS_002 entered')
        local boss=b.state().actor
        assert(boss.kind=='BS_002')
        local bx,by=pos(boss)
        put(h1,bx-295,by);fill(h1)
        if h2 then put(h2,bx-370,by+210);fill(h2) end
        wait(8);capture('boss')
        local function warning(kind,last)
            local found
            await(function()
                local w=b.state().attacks.warnings[1]
                if w and w.kind==kind and (not last or w.group~=last) then found=w end
                return found
            end,260,'native '..kind..' warning')
            return found
        end
        local tongue=warning('tongue')
        clock(tongue.warned+8);capture('tongue',tongue);wait(4)
        put(h1,tongue.x+300*tongue.dx-145*tongue.dy,tongue.y+300*tongue.dy+145*tongue.dx)
        if h2 then put(h2,tongue.x+390*tongue.dx,tongue.y+390*tongue.dy) end
        local before1,before2=h1.unit:get_hp(),comparison.unit:get_hp()
        clock(tongue.warned+19);capture('tongue_after_dodge',tongue)
        clock(tongue.fire_at)
        local dodged_hp=h1.unit:get_hp()
        local entered=tongue
        if not h2 then
            entered=warning('tongue',tongue.group)
            put(h1,entered.x+390*entered.dx,entered.y+390*entered.dy)
            before2=h1.unit:get_hp();clock(entered.fire_at)
        end
        verify('tongue_dodge_enter',tongue.target_id==1 and tongue.fire_at-tongue.warned==24 and dodged_hp==before1
            and comparison.unit:get_hp()<before2 and hits[entered.group] and hits[entered.group][comparison.id],
            ('dodge_group=%d enter_group=%d locked=P%d w=%d fire=%d safe=%.2f_to_%.2f enter=P%d_%.2f_to_%.2f')
            :format(tongue.group,entered.group,tongue.target_id,tongue.warned,tongue.fire_at,before1,dodged_hp,comparison.id,before2,comparison.unit:get_hp()))
        boss.unit:set_hp(b.state().max_hp*.66)
        await(function() return b.state().phase==2 end,10,'phase two')
        bx,by=pos(boss);put(h1,bx-290,by)
        if h2 then put(h2,bx-390,by+195) end
        local opening=warning('whirl')
        clock(opening.warned+8);capture('whirl',opening);wait(4)
        put(h1,opening.x-210*opening.dy,opening.y+210*opening.dx)
        if h2 then put(h2,opening.x+opening.dx*5,opening.y+opening.dy*5) end
        before1,before2=h1.unit:get_hp(),comparison.unit:get_hp()
        clock(opening.warned+20);capture('whirl_after_dodge',opening)
        clock(opening.fire_at)
        dodged_hp=h1.unit:get_hp()
        if not h2 then
            local wind=assert(b.state().attacks.shots[1])
            put(h1,wind.x+wind.dx*5,wind.y+wind.dy*5)
            before2=h1.unit:get_hp();wait(1)
        end
        verify('whirl_dodge_enter',opening.target_id==1 and opening.fire_at-opening.warned==32 and
            b.state().attacks.shot_count==1 and dodged_hp==before1 and comparison.unit:get_hp()<before2,
            ('g=%d locked=P%d w=%d fire=%d safe=%.2f_to_%.2f enter=P%d_%.2f_to_%.2f')
            :format(opening.group,opening.target_id,opening.warned,opening.fire_at,before1,dodged_hp,comparison.id,before2,comparison.unit:get_hp()))
        clock(opening.fire_at+8);capture('whirl_active',assert(b.state().attacks.shots[1]))
        for _=c.spell_stats(h1,'SP_003').spell_level+1,7 do
            local ok,change=c.apply_upgrade(h1,'SP_003');assert(ok);g.on_spell_level(1,'SP_003',change.before,change.after)
        end
        g.activate_pending();await(function()return g.paused() and b.state().paused end,20,'actual attunement freezes boss')
        local freeze=ctx.tick()
        local pause_hp=comparison.unit:get_hp()
        wait(5);capture('whirl_pause');wait(26)
        verify('active_whirl_cleared_on_choice',ctx.tick()==freeze and b.state().attacks.shot_count==0 and ends[opening.group]=='pause' and comparison.unit:get_hp()==pause_hp)
        owners('native_attunement',function(id) return id~=1 or ctx.choice_view.test_native_click(1) end)
        await(function() return not g.paused() and not b.state().paused end,55,'resume')
        local bs=ctx.layout.springs[3]
        put(boss,bs.x,bs.y);put(h1,bs.x-410,bs.y);fill(h1)
        if h2 then put(h2,bs.x-465,bs.y+195);fill(h2) end
        await(function() return f.state().springs[bs.id].warning~=nil end,190,'boss spring warning')
        local fire=f.state().springs[bs.id].warning;clock(fire-1)
        put(boss,bs.x,bs.y)
        local old=boss.unit:get_hp()
        clock(fire)
        local sx,sy=pos(boss)
        verify('boss_immune_to_spring',immune[bs.id]==boss.id and old==boss.unit:get_hp() and math.abs(sx-bs.x)+math.abs(sy-bs.y)<1,
            ('spring=%s target=%d tick=%d hp=%.2f after=%.2f x=%.2f y=%.2f'):format(bs.id,boss.id,fire,old,boss.unit:get_hp(),sx,sy))
        local function live_whirl()
            local active
            await(function() active=b.state().attacks.shots[1];return active end,260,'live whirl')
            return active
        end
        fill(h1);fill(comparison)
        local oldwind=live_whirl()
        boss.unit:set_hp(b.state().max_hp*.32)
        await(function() return b.state().phase==3 end,12,'phase three')
        local last1,last2=h1.unit:get_hp(),comparison.unit:get_hp()
        wait(17)
        verify('active_whirl_cleared_on_phase',ends[oldwind.group]=='phase' and b.state().attacks.shot_count==0
            and h1.unit:get_hp()==last1 and comparison.unit:get_hp()==last2,('group=%d'):format(oldwind.group))
        fill(h1);fill(comparison)
        local finalwind=live_whirl()
        boss.unit:kill_by(h1.unit)
        await(function() return ctx.training.phase()=='result' end,170,'real victory')
        verify('active_whirl_cleared_on_death',ends[finalwind.group]=='boss_dead' and b.state().attacks.shot_count==0,
            ('group=%d removed=%s'):format(finalwind.group,tostring(ends[finalwind.group])))
        capture('result');wait(22)
        owners('return',function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
        await(function()return ctx.round()==2 and ctx.training.phase()=='prepare' end,100,'fresh camp')
        wait(52);capture('back');wait(16)
        verify('no_old_frost_or_warnings',not f.state().active and f.state().view.jets==0 and b.state().attacks.shot_count==0 and b.state().attacks.pending_count==0)
        check('all_mechanism_checks',#failures==0,table.concat(failures,','))
    end)
    return function(event,detail)
        if event=='INPUT' then
            local id,mask=detail:match('player=(%d+).-mask=(%d+)')
            if id then masks[tonumber(id)]=tonumber(mask) end
        elseif event=='BROOD_HIT' then
            local g,id=detail:match('group=(%d+).-seat=(%d+)')
            if g then g=tonumber(g);hits[g]=hits[g] or {};hits[g][tonumber(id)]=true end
        elseif event=='WHIRL_END' then
            local g,why=detail:match('group=(%d+) reason=(%S+)');if g then ends[tonumber(g)]=why end
        elseif event=='FROST_SPRING_IMMUNE' then
            local spring,id=detail:match('spring=(%S+) target=(%d+)');if spring then immune[spring]=tonumber(id) end
        end
    end
end
return Check
