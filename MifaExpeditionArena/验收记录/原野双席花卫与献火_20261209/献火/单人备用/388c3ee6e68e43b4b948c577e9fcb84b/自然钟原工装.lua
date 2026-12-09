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
        check('one_seat_open',s.phase=='active' and s.tick==8000 and s.participants==1 and s.collected==0 and s.total==2)
        move(center.x-160,center.y-105)
        wait(28)
        hud('open','当前目标 · 献火镇域','0 / 2')
        image('open')
        wait(12)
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
        kill(-90,-105,'EN_012',1)
        await(function() return r.state().phase=='success' end,8,'event success')
        hud('done','目标完成 · 献火镇域')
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
        move(center.x,center.y+99)
        local mob=assert(ctx.enemies.spawn(center.x,center.y,{kind='EN_001',fixture=true,stationary=true}))
        local hero=c.hero(1)
        for i=1,8 do
            if not c.alive(hero) then break end
            c.melee(mob,hero,hero.unit:get_attr('最大生命')*4,1000)
        end
        await(function() return ctx.training.phase()=='result' and ctx.training.state(1).save_status=='saved' end,320,'solo result')
        owners('back',function() return ctx.round_view.test_native_click('return') end)
        depart(2)
        wait(10)
        check('reopen_clear',r.state().phase=='waiting' and not r.state().center and #r.state().targets==0
            and #g.queue(1)==0 and not g.paused() and not ctx.choice_view.inspect().visible and not ctx.seal_view.inspect().visible)
        image('restart')
        wait(12)
    end)
end
return Check
