-- Two native seats share the normal event clock and pickup pass. Only the boundary replay
-- rounds skip the already observed opening five minutes.
local Check={save_backend=require('mifa_natural_party_check').room_accounts()}

function Check.start(ctx)
    local c,g,spores=ctx.combat,ctx.growth,ctx.spores
    local final_mark
    local function position(unit,x,y)
        unit:stop()
        unit:set_point(ctx.point(x,y),false)
    end
    local function distances(mark)
        local out={}
        for seat=1,2 do
            local p=c.hero(seat).unit:get_point()
            out[seat]=(p:get_x()-mark.x)^2+(p:get_y()-mark.y)^2
        end
        return out[1],out[2]
    end
    require('mifa_native_scenario').start(ctx,'NIGHTSPORES',600,function(wait,await,check,owners)
        local function capture(label)
            if arg.lua_mifa_capture~='yes' then return end
            y3.player.with_local(function(viewer)
                GameAPI.screenshot_func_for_lua('MifaArenaCaptures',
                    ('nightspores_%s_p%d_%s'):format(ctx.run,viewer:get_id(),label),1280,720)
            end)
        end
        local function open_round(number)
            owners(number==1 and 'camp_ready' or 'camp_'..number,function()
                return ctx.round()==number and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible
            end)
            owners('depart_'..number,function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
            await(function() return ctx.training.phase()=='battle' end,120,'departure')
            ctx.enemies.set_spawning(false)
            ctx.enemies.set_ai(false)
            c.set_autocast(false)
            for _,actor in ipairs(ctx.enemies.targets()) do c.remove(actor,'spore_setup') end
            for seat=1,2 do position(c.hero(seat).unit,-260,(seat==1 and -180 or 180)) end
            check('fresh_'..number,spores.state().phase=='waiting' and #spores.state().targets==0
                and not ctx.seal_view.inspect().visible and not g.paused())
        end
        local function to_window(number)
            if number==1 then
                local previous=ctx.tick()
                assert(previous<100)
                while ctx.tick()<ctx.expedition.spores_start-1 do
                    wait(1)
                    local tick=ctx.tick()
                    assert(tick>=previous and tick-previous<=2 and not g.paused(),'field clock interrupted')
                    if tick//1000~=previous//1000 then ctx.record('SPORE_NATURAL_CLOCK','sample='..tick) end
                    previous=tick
                end
            else
                ctx.revisit_spore_window()
            end
            check('prewindow_'..number,ctx.tick()==5999 and spores.state().phase=='waiting')
            await(function() return spores.state().phase=='active' end,3,'spores did not open')
            local s=spores.state()
            check('open_'..number,ctx.tick()==6000 and s.total==8 and s.collected==0
                and s.deadline==7800 and s.participants==2,'natural='..(number==1 and 1 or 0))
            local marks={table.unpack(s.targets)}
            for _,m in ipairs(marks) do assert(m.effect and GameAPI.sfx_is_exist(m.effect.handle)) end
            return marks
        end
        local function picked(seat,m)
            local before=spores.state().collected
            position(c.hero(seat).unit,m.x,m.y)
            await(function() return spores.state().collected==before+1 end,6,'single spore pickup')
            assert(not m.effect)
        end
        local function marker_cleanup(name,marks,handles)
            wait(6)
            local gone=#spores.state().targets==0
            for i,m in ipairs(marks) do
                gone=gone and not m.effect and not GameAPI.sfx_is_exist(handles[i])
            end
            check(name,gone,'retired='..#marks)
        end
        local function handles(marks)
            local result={}
            for i,m in ipairs(marks) do result[i]=m.effect.handle end
            return result
        end
        local function hud(stage,mode)
            owners(stage,function(seat)
                local s=ctx.seal_view.inspect()
                local ok
                if mode=='hide' then ok=not s.visible and s.markers==0
                elseif mode=='success' then ok=s.visible and s.title=='目标完成 · 拾集夜孢' and s.markers==0
                elseif mode=='timeout' then ok=s.visible and s.title=='目标未完成 · 夜孢超时' and s.markers==0
                else ok=s.visible and s.markers==1 and s.title=='当前目标 · 拾集夜孢'
                    and s.clock_text:find(mode,1,true) and s.lines[1]:find('最近夜孢',1,true) end
                if ok then ctx.record('SPORE_SEAT_HUD',('stage=%s seat=%d markers=%d title=%s line=%s'):format(
                    stage,seat,s.markers,(s.title or '-'):gsub('%s','_'),
                    (s.markers>0 and s.lines[1] or '-'):gsub('%s','_'))) end
                return not not ok
            end)
        end
        local function result_and_return(number,outcome)
            await(function() return ctx.training.phase()=='result' end,300,'settlement not reached')
            owners('saved_'..number,function(seat)
                local s=ctx.training.state(seat)
                return s.result and s.result.outcome==outcome and s.save_status=='saved'
                    and not ctx.seal_view.inspect().visible and #spores.state().targets==0
            end)
            owners('return_'..number,function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
            await(function() return ctx.round()==number+1 and ctx.training.phase()=='prepare' end,120,'no camp')
        end
        local function assailant()
            for _,p in ipairs({{500,-380},{-440,190},{100,-600},{550,480}}) do
                local mob=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',fixture=true,stationary=true})
                if mob then return mob end
            end
            error('no fixture enemy site')
        end
        local function down(mob,id)
            local h=c.hero(id)
            assert(c.melee(mob,h,h.unit:get_attr('最大生命')*4,15000),'native lethal hit')
        end

        open_round(1)
        local marks=to_window(1)
        local fx=handles(marks)
        hud('open_map','0 / 8')
        capture('open')
        wait(9)
        for i=1,7 do picked(i%2==1 and 1 or 2,marks[i]) end
        final_mark=marks[8]
        for seat=1,2 do position(c.hero(seat).unit,final_mark.x+(seat==1 and -96 or 96),final_mark.y) end
        wait(4)
        hud('last_spore','7 / 8')
        capture('last')
        wait(10)
        check('outside_both',spores.state().remaining==1 and final_mark.effect~=nil)
        for seat=1,2 do position(c.hero(seat).unit,final_mark.x+(seat==1 and -60 or 60),final_mark.y) end
        local armed=ctx.tick()
        local a,b=distances(final_mark)
        check('both_armed',a<=80^2 and b<=80^2,('slot=%d p1=%.12f p2=%.12f'):format(final_mark.slot,math.sqrt(a),math.sqrt(b)))
        await(function() return spores.state().phase=='success' end,3,'no last spore')
        check('next_tick_success',ctx.tick()==armed+1 and spores.state().collected==8 and spores.state().remaining==0)
        marker_cleanup('all_eight_retired',marks,fx)
        hud('success_map','success')
        owners('award_cards',function(id)
            local s=g.choice_state(id)
            return s and s.kind=='event' and s.event=='EV_001' and ctx.choice_view.inspect().visible
        end)
        capture('awards')
        wait(8)
        owners('take_event',function() return ctx.choice_view.test_native_click(1) end)
        await(function() return not g.paused() end,180,'choice pending')
        wait(66)
        hud('success_hidden','hide')
        ctx.finish_spore_field()
        await(function() return ctx.training.phase()=='boss' end,6,'boss entry')
        wait(22)
        local boss=ctx.boss.state().actor
        local at=boss.unit:get_point()
        position(c.hero(1).unit,at:get_x()-105,at:get_y())
        boss.unit:set_hp(1)
        assert(c.cast(c.hero(1),boss),'no boss projectile')
        result_and_return(1,'win')

        open_round(2)
        marks=to_window(2)
        fx=handles(marks)
        picked(2,marks[1])
        position(c.hero(2).unit,-260,180)
        await(function() return ctx.tick()>=7799 end,1820,'timeout boundary')
        check('timeout_minus_one',ctx.tick()==7799 and spores.state().phase=='active' and spores.state().remaining==7)
        wait(1)
        check('deadline_timeout',ctx.tick()==7800 and spores.state().phase=='timeout' and spores.state().collected==1)
        marker_cleanup('timeout_retired',marks,fx)
        hud('timeout_map','timeout')
        capture('timeout')
        wait(65)
        hud('timeout_hidden','hide')
        local mob=assailant()
        down(mob,1);down(mob,2)
        result_and_return(2,'loss')

        open_round(3)
        marks=to_window(3)
        fx=handles(marks)
        mob=assailant()
        down(mob,2)
        await(function() return ctx.ghost.unit(2)~=nil end,15,'ghost missing')
        position(ctx.ghost.unit(2),marks[1].x,marks[1].y)
        wait(4)
        local ghost=ctx.ghost.unit(2):get_point()
        check('ghost_cannot_collect',spores.state().collected==0 and #spores.state().targets==8
            and (ghost:get_x()-marks[1].x)^2+(ghost:get_y()-marks[1].y)^2<=80^2)
        down(mob,1)
        result_and_return(3,'loss')
        marker_cleanup('exit_retired',marks,fx)
        open_round(4)
        hud('reopened_empty','hide')
        capture('restart')
        wait(8)
        marks=to_window(4)
        fx=handles(marks)
        for i=1,7 do picked(1,marks[i]) end
        final_mark=marks[8]
        ctx.seek_last_spore_deadline()
        for seat=1,2 do position(c.hero(seat).unit,final_mark.x+(seat==1 and -45 or 65),final_mark.y) end
        check('deadline_armed',ctx.tick()==7799 and spores.state().remaining==1)
        wait(1)
        check('deadline_success',ctx.tick()==7800 and spores.state().phase=='success' and spores.state().collected==8)
        marker_cleanup('deadline_retired',marks,fx)
        owners('deadline_cards',function(id)
            return g.choice_state(id).event=='EV_001' and ctx.choice_view.test_native_click(1)
        end)
        await(function() return not g.paused() end,180,'deadline award pending')
    end)
    return function(event,detail)
        if event=='SPORE_PICKUP' and final_mark and detail:find('collected=8 ',1,true) then
            local a,b=distances(final_mark)
            ctx.record('SPORE_CONTEST',('slot=%d p1=%.12f p2=%.12f d1sq=%.17g d2sq=%.17g live1=%d live2=%d'):format(
                final_mark.slot,math.sqrt(a),math.sqrt(b),a,b,c.alive(c.hero(1)) and 1 or 0,c.alive(c.hero(2)) and 1 or 0))
        end
    end
end
return Check
