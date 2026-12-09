-- In an ordinary one-player editor room, use real projectiles and dispatch owned UI button paths.
local Check={}
function Check.start(ctx)
    local c,g,r=ctx.combat,ctx.growth,ctx.rite
    require('mifa_native_scenario').start(ctx,'FIRESOLO',660,function(wait,await,check,owners)
        local function image(stage)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','firesolo_'..ctx.run..'_p1_'..stage,1280,720)
        end
        local function move(x,y)
            local u=c.hero(1).unit
            u:stop()
            u:set_point(ctx.point(x,y),false)
        end
        local function depart(round)
            assert(#ctx.roster()==1 and ctx.roster()[1]==1)
            owners('camp_'..round,function()
                if ctx.training.phase()~='prepare' or ctx.round()~=round then return false end
                local meta=ctx.round_view.inspect().meta
                if not meta or not meta.visible then return false end
                if meta.tab=='roles' then
                    ctx.round_view.test_native_click(require('mifa_roles').default)
                    return false
                end
                return meta.tab=='prepare' and ctx.training.state(1).can_start==true
            end)
            owners('depart_'..round,function() return ctx.round_view.test_native_click('start') end)
            await(function() return ctx.training.phase()=='battle' end,150,'departure')
            ctx.enemies.set_spawning(false)
            ctx.enemies.set_ai(false)
            c.set_autocast(false)
            for _,mob in ipairs(ctx.enemies.targets()) do c.remove(mob,'solo_setup') end
        end
        local function hud(name,title,progress)
            owners(name,function(seat)
                local s=ctx.seal_view.inspect()
                local line=s.lines and s.lines[1] or ''
                local good=s.visible and s.title==title and s.markers==(progress and 1 or 0)
                    and (not progress or s.clock_text and s.clock_text:find(progress,1,true)
                        and line:find('圈内击杀 · 圈心',1,true))
                if good then ctx.record('RITE_SOLO_HUD',('stage=%s seat=%d title=%s progress=%s line=%s')
                    :format(name,seat,title,s.clock_text or '-',progress and line or '-')) end
                return not not good
            end)
        end
        depart(1)
        assert(ctx.tick()<120)
        move(-220,-150)
        if ctx.near_window then ctx.near_window() end
        local last=ctx.tick()
        while last<8000 do
            wait(1)
            local tick=ctx.tick()
            assert(tick>=last and tick-last<=2 and not g.paused(),'battle clock interrupted')
            if tick//1000>last//1000 then ctx.record('RITE_SOLO_CLOCK','sample='..tick) end
            last=tick
        end
        local s=r.state()
        local center=assert(s.center)
        local function geometry(stage)
            local ring=ctx.seal_view.inspect().ring
            assert(ring and ring.visible and ring.rx>0 and ring.ry>0,'native ring invisible: '..stage)
            local points={}
            for i=1,48 do
                local angle=i*math.pi/24
                local world=ctx.point(center.x+300*math.cos(angle),center.y+300*math.sin(angle))
                local pos=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(world.handle))
                points[#points+1]=('%.3f,%.3f'):format(pos:get_x(),pos:get_y())
            end
            ctx.record('RITE_RING_PROJECTED',('stage=%s cx=%.3f cy=%.3f rx=%.3f ry=%.3f viewport=%dx%d points=%s')
                :format(stage,ring.cx,ring.cy,ring.rx,ring.ry,y3.ui.get_window_width(),y3.ui.get_window_height(),table.concat(points,'|')))
        end
        check('one_seat_open',s.phase=='active' and s.tick==8000 and s.participants==1 and s.collected==0 and s.total==2)
        move(center.x-160,center.y-105)
        wait(28)
        hud('open','当前目标 · 献火镇域','0 / 2')
        if ctx.near_window then geometry('open') end
        image('open')
        wait(12)
        if ctx.near_window then
            move(center.x+610,center.y+145)
            wait(35)
            hud('far','当前目标 · 献火镇域','0 / 2')
            geometry('far')
            image('far')
            wait(10)
            move(center.x-160,center.y-105)
        end
        local function kill(dx,dy,kind,expected)
            local before=r.state().collected
            local mob=assert(ctx.enemies.spawn(center.x+dx,center.y+dy,{kind=kind,fixture=true,stationary=true,hp=1}))
            assert(c.cast(c.hero(1),mob))
            await(function() return mob.death_recorded end,50,'projectile did not land')
            local x,y=assert(mob.death_x),assert(mob.death_y)
            local actual=((x-center.x)^2+(y-center.y)^2)^.5
            check('corpse_'..mob.id,r.state().collected==before+expected and math.abs(actual-(dx^2+dy^2)^.5)<.002,
                ('target=%d player=%d x=%.6f y=%.6f radius=%.6f before=%d after=%d death_tick=%d')
                :format(mob.id,mob.last_source,x,y,actual,before,r.state().collected,mob.death_tick))
        end
        kill(301,0,'EN_001',0)
        move(center.x-705,center.y+60)
        kill(-300,0,'EN_005',1)
        hud('rim','当前目标 · 献火镇域','1 / 2')
        image('rim')
        wait(12)
        local function last_shot(distance,expected)
            local before=r.state().collected
            local retained_center=r.state().center
            assert(before==1 and retained_center)
            move(retained_center.x,retained_center.y+distance+65)
            local victim=assert(ctx.enemies.spawn(retained_center.x,retained_center.y+distance,
                {kind='EN_005',fixture=true,stationary=true,hp=1}))
            local previous=ctx.tick()
            while previous<9199 do
                wait(1)
                assert(ctx.tick()>=previous and ctx.tick()-previous<=2 and not g.paused(),'field stopped')
                previous=ctx.tick()
            end
            assert(ctx.tick()==9199 and r.state().phase=='active' and r.state().collected==1)
            local shot=assert(c.cast(c.hero(1),victim),'deadline native projectile')
            ctx.record('RITE_SOLO_ARMED',('target=%d radius=%d key=%s collected=%d source=1'):format(victim.id,distance,shot.key,before))
            wait(1)
            local final=r.state()
            local x,y=assert(victim.death_x),assert(victim.death_y)
            local measured=((x-retained_center.x)^2+(y-retained_center.y)^2)^.5
            check('last_death_'..expected,final.ended==9200 and final.phase==expected and victim.death_tick==9200
                and math.abs(distance-measured)<.002 and victim.last_source==1,
                ('target=%d x=%.6f y=%.6f radius=%.6f before=%d after=%d death_tick=%d')
                :format(victim.id,x,y,measured,before,final.collected,victim.death_tick))
        end
        if ctx.deadline_probe then last_shot(275,'success') else kill(-90,-105,'EN_012',1) end
        await(function() return r.state().phase=='success' end,8,'event success')
        hud('done','目标完成 · 献火镇域')
        if ctx.near_window then check('success_retires_ring',not ctx.seal_view.inspect().ring) end
        owners('offer',function() return g.choice_state(1).event=='EV_004' and ctx.choice_view.inspect().visible end)
        local offer=g.choice_state(1)
        wait(10)
        image('awards')
        wait(12)
        owners('claim',function() return ctx.choice_view.test_native_click(1) end)
        await(function() return not g.paused() end,100,'reward waiting')
        local ok,why=g.submit(1,1,offer.batch_id,offer.reward_id,offer.choices[1].id,'ui',offer.revision)
        check('no_second_award',ok and why=='already_submitted','reward='..offer.reward_id)
        wait(72)
        check('old_ring_retired',not r.state().center and #r.state().targets==0 and not ctx.seal_view.inspect().visible)
        if ctx.near_window then image('after');wait(12) end
        move(center.x,center.y+99)
        local mob=assert(ctx.enemies.spawn(center.x,center.y,{kind='EN_001',fixture=true,stationary=true}))
        local hero=c.hero(1)
        for i=1,8 do
            if not c.alive(hero) then break end
            c.melee(mob,hero,hero.unit:get_attr('最大生命')*4,1000)
        end
        await(function() return ctx.training.phase()=='result' and ctx.training.state(1).save_status=='saved' end,320,'solo result')
        wait(35)
        local attempts=0
        for i=1,220 do
            if ctx.round()==2 and ctx.training.phase()=='prepare' then break end
            if i%20==1 then
                local view=ctx.round_view.inspect()
                local action=view.buttons and view.buttons['return']
                if action and action.visible and action.enabled and ctx.training.state(1).can_return then
                    attempts=attempts+1
                    ctx.round_view.test_native_click('return')
                end
            end
            wait(1)
        end
        local via='native_button'
        if ctx.round()==1 then
            local state=ctx.training.state(1)
            assert(state.phase=='result' and state.can_return,'return not available')
            via='settlement_controller'
            local accepted,why=ctx.training.request(1,1,'return',state.attempt or 0)
            ctx.record('RITE_SOLO_RETURN_FALLBACK',('native_attempts=%d accepted=%s reason=%s')
                :format(attempts,tostring(accepted),tostring(why)))
            assert(accepted,'return request rejected')
            await(function() return ctx.round()==2 and ctx.training.phase()=='prepare' end,85,'return failed')
        end
        check('back',ctx.round()==2 and ctx.training.phase()=='prepare',('attempts=%d via=%s'):format(attempts,via))
        depart(2)
        wait(10)
        check('reopen_clear',r.state().phase=='waiting' and not r.state().center and #r.state().targets==0
            and #g.queue(1)==0 and not g.paused() and not ctx.choice_view.inspect().visible and not ctx.seal_view.inspect().visible
            and not ctx.seal_view.inspect().ring)
        image('restart')
        wait(12)
        if ctx.deadline_probe then
            ctx.near_window()
            await(function() return r.state().phase=='active' end,16,'second natural event opening')
            center=assert(r.state().center)
            move(center.x-705,center.y+60)
            kill(-300,0,'EN_001',1)
            wait(12)
            last_shot(301,'timeout')
            hud('timeout','目标未完成 · 献火超时')
            local closed=r.state()
            check('outside_at_deadline_no_award',closed.collected==1 and closed.total==2 and not closed.center and not g.paused()
                and #g.queue(1)==0 and not ctx.choice_view.inspect().visible and not ctx.seal_view.inspect().ring)
            image('timeout')
            wait(12)
        end
    end)
end
return Check
