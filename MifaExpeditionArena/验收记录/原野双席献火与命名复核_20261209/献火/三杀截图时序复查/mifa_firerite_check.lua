-- Two graphical owners in an isolated native project. Only combat inputs/targets are controlled.
local Check={save_backend=require('mifa_natural_party_check').room_accounts()}

function Check.start(ctx)
    local c,g,rite=ctx.combat,ctx.growth,ctx.fire_rite
    local function move(seat,x,y)
        local u=c.hero(seat).unit
        u:stop()
        u:set_point(ctx.point(x,y),false)
    end
    local function capture(stage)
        y3.player.with_local(function(p)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                ('firerite_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
        end)
    end
    local function target(x,y,kind)
        local mob,why=ctx.enemies.spawn(x,y,{kind=kind,fixture=true,stationary=true,hp=1})
        assert(mob,'spawn '..tostring(why))
        return mob
    end
    require('mifa_native_scenario').start(ctx,'FIRERITE',720,function(wait,await,check,owners)
        local function open(round)
            owners(round==1 and 'camp_ready' or 'camp_two',function()
                return ctx.training.phase()=='prepare' and ctx.round()==round and ctx.round_view.inspect().visible
            end)
            owners('depart_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
            await(function() return ctx.training.phase()=='battle' end,200,'no field')
            ctx.enemies.set_spawning(false)
            ctx.enemies.set_ai(false)
            c.set_autocast(false)
            for _,mob in ipairs(ctx.enemies.targets()) do c.remove(mob,'rite_setup') end
        end
        local function clock_to(goal)
            local previous=ctx.tick()
            while previous<goal do
                wait(1)
                local tick=ctx.tick()
                assert(tick>=previous and tick-previous<=2 and not g.paused(),'battle clock interrupted at '..tick)
                if tick//1000>previous//1000 then ctx.record('RITE_CLOCK_SAMPLE','sample='..tick) end
                previous=tick
            end
            assert(ctx.tick()==goal,'clock missed '..goal)
        end
        local function projected(stage,seat,s)
            local reach=rite.state()
            local circle=reach.center
            local points={}
            for i=1,48 do
                local ang=i*math.pi/24
                local world=ctx.point(circle.x+reach.radius*math.cos(ang),circle.y+reach.radius*math.sin(ang))
                local p=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(world.handle))
                points[#points+1]=('%.3f,%.3f'):format(p:get_x(),p:get_y())
            end
            ctx.record('RITE_PAIR_PROJECTED',('stage=%s seat=%d cx=%.3f cy=%.3f rx=%.3f ry=%.3f viewport=%dx%d points=%s')
                :format(stage,seat,s.cx,s.cy,s.rx,s.ry,y3.ui.get_window_width(),y3.ui.get_window_height(),table.concat(points,'|')))
        end
        local function hud(stage,title,progress)
            owners(stage,function(seat)
                local s=ctx.seal_view.inspect()
                local line=s.lines and s.lines[1] or ''
                local ring_ok=progress and s.ring and s.ring.visible and s.ring.rx>0 and s.ring.ry>0
                    or not progress and not s.ring
                local ok=ring_ok and s.visible and s.title==title and s.markers==(progress and 1 or 0)
                    and (not progress or s.clock_text and s.clock_text:find(progress,1,true)
                    and line:find('圈内击杀 · 圈心',1,true) and line:find('米',1,true))
                if ok then
                    if progress then projected(stage,seat,s.ring) end
                    ctx.record('RITE_LOCAL_HUD',('stage=%s seat=%d title=%s markers=%d clock=%s line=%s')
                        :format(stage,seat,s.title,s.markers,s.clock_text or '-',progress and line or '-'))
                end
                return not not ok
            end)
        end
        open(1)
        assert(ctx.tick()<120)
        move(1,-220,-150)
        move(2,-220,150)
        check('clean_departure',rite.state().phase=='waiting' and #rite.state().targets==0)
        ctx.revisit_fire_window()
        clock_to(7999)
        wait(1)
        local initial=rite.state()
        local center=assert(initial.center,'circle missing')
        check('natural_open',initial.tick==8000 and initial.phase=='active' and initial.participants==2
            and initial.total==4 and initial.collected==0 and initial.deadline==9200 and #initial.targets==1,
            ('center_x=%g center_y=%g radius=%d'):format(center.x,center.y,initial.radius))
        move(1,center.x-210,center.y-140)
        move(2,center.x+210,center.y+140)
        wait(30)
        hud('open_hud','当前目标 · 献火镇域','0 / 4')
        capture('open')
        wait(18)
        local function aim(seat,dx,dy,kind,expected)
            local mob=target(center.x+dx,center.y+dy,kind)
            local before=rite.state().collected
            local shot=assert(c.cast(c.hero(seat),mob),'no shot from seat '..seat)
            await(function() return mob.death_recorded end,45,'no death for '..shot.key)
            local x,y=assert(mob.death_x),assert(mob.death_y)
            local radius=math.sqrt((x-center.x)^2+(y-center.y)^2)
            local reference=math.sqrt(dx^2+dy^2)
            local hero=c.hero(seat).unit:get_point()
            local hero_radius=math.sqrt((hero:get_x()-center.x)^2+(hero:get_y()-center.y)^2)
            check('death_'..mob.id,math.abs(radius-reference)<.002 and mob.last_source==seat
                and rite.state().collected==before+expected,('target=%d life=%d source=%d x=%.6f y=%.6f radius=%.6f hero_radius=%.3f before=%d after=%d death_tick=%d')
                :format(mob.id,mob.life,seat,x,y,radius,hero_radius,before,rite.state().collected,mob.death_tick))
        end
        -- The first attacker is inside for an outside corpse. The second is outside for a rim corpse.
        move(1,center.x-90,center.y+75)
        move(2,center.x-715,center.y+70)
        aim(1,301,0,'EN_001',0)
        move(1,center.x+640,center.y-230)
        aim(2,-300,0,'EN_005',1)
        move(2,center.x-665,center.y+180)
        aim(1,160,-125,'EN_012',1)
        aim(2,-105,-130,'EN_001',1)
        local function locations(label)
            local a,b=c.hero(1).unit:get_point(),c.hero(2).unit:get_point()
            ctx.record('RITE_STATIC_HEROES',('stage=%s x1=%.4f y1=%.4f x2=%.4f y2=%.4f progress=%d')
                :format(label,a:get_x(),a:get_y(),b:get_x(),b:get_y(),rite.state().collected))
        end
        locations('still_begin')
        wait(50)
        hud('three_hud','当前目标 · 献火镇域','3 / 4')
        locations('capture_a')
        capture('three')
        wait(40)
        hud('three_hold_hud','当前目标 · 献火镇域','3 / 4')
        locations('capture_b')
        capture('three_hold')
        wait(42)
        locations('still_end')
        -- Keep the actors away from earlier experience drops until the native event choice is settled.
        move(1,center.x-665,center.y+180)
        move(2,center.x,center.y+340)
        local final=target(center.x,center.y+275,'EN_005')
        clock_to(9199)
        local shot=assert(c.cast(c.hero(2),final),'no deadline shot')
        check('armed_last_tick',rite.state().collected==3 and rite.state().phase=='active' and ctx.tick()==9199,
            ('target=%d shot=%s'):format(final.id,shot.key))
        wait(1)
        local result=rite.state()
        check('success_at_deadline',result.phase=='success' and result.collected==4 and result.ended==9200
            and final.death_recorded and final.death_tick==9200 and #result.targets==0 and not result.center,
            ('target=%d death_tick=%s phase=%s progress=%d x=%s y=%s'):format(final.id,tostring(final.death_tick),
               result.phase,result.collected,tostring(final.death_x),tostring(final.death_y)))
        hud('completed_hud','目标完成 · 献火镇域')
        owners('both_cards',function(seat)
            local s=g.choice_state(seat)
            return s.event=='EV_004' and s.kind=='event' and not s.submitted and s.choices[1] and ctx.choice_view.inspect().visible
        end)
        local p1,p2=g.choice_state(1),g.choice_state(2)
        check('personal_reward_ids',p1.reward_id~=p2.reward_id and p1.batch_id==p2.batch_id,
            ('batch=%s p1=%s p2=%s'):format(p1.batch_id,p1.reward_id,p2.reward_id))
        wait(9)
        capture('awards')
        wait(12)
        owners('take_first',function(seat) return seat~=1 or ctx.choice_view.test_native_click(1) end)
        await(function() return g.choice_state(1).submitted end,100,'P1 click did not land')
        check('second_still_open',g.paused() and not g.choice_state(2).submitted)
        owners('take_second',function(seat) return seat~=2 or ctx.choice_view.test_native_click(1) end)
        await(function() return not g.paused() end,160,'still waiting for choice')
        for seat,s in ipairs({p1,p2}) do
            local ok,why=g.submit(seat,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision)
            check('replayed_'..seat,ok and why=='already_submitted','status='..tostring(why))
        end
        wait(75)
        owners('cleared_after_win',function()
            local view=ctx.seal_view.inspect()
            return not view.visible and not view.ring and not rite.state().center and not g.choice_state(1).active
        end)
        capture('after')
        wait(12)
        local mob=target(center.x-130,center.y+40,'EN_001')
        for seat=1,2 do
            local hero=c.hero(seat)
            move(seat,center.x-120,center.y+seat*40)
            for attempt=1,6 do
                if not c.alive(hero) then break end
                c.melee(mob,hero,hero.unit:get_attr('最大生命')*4,1500)
            end
            assert(not c.alive(hero),'fixture knockout')
        end
        await(function() return ctx.training.phase()=='result' end,300,'no result')
        owners('saved_result',function(id) return ctx.training.state(id).save_status=='saved' end)
        wait(35)
        owners('return',function(seat)
            if seat~=1 then return true end
            local b=ctx.round_view.inspect().buttons['return']
            return b and b.visible and b.enabled and ctx.training.state(1).can_return and ctx.round_view.test_native_click('return')
        end)
        for i=1,220 do
            if ctx.round()==2 and ctx.training.phase()=='prepare' then break end
            if i%20==0 then
                y3.player.with_local(function(p)
                    if p:get_id()==1 and ctx.round()==1 and ctx.training.state(1).can_return then
                        ctx.round_view.test_native_click('return')
                    end
                end)
            end
            wait(1)
        end
        check('returned_to_camp',ctx.round()==2 and ctx.training.phase()=='prepare')
        open(2)
        owners('reopened_hud',function()
            local view=ctx.seal_view.inspect()
            return not view.visible and not view.ring and not ctx.choice_view.inspect().visible
        end)
        local fresh=rite.state()
        check('reopened_no_claim',fresh.phase=='waiting' and fresh.collected==0 and #fresh.targets==0 and not fresh.center
            and not g.paused() and #g.queue(1)==0 and #g.queue(2)==0)
        wait(10)
        capture('restart')
        wait(12)
    end)
end
return Check
