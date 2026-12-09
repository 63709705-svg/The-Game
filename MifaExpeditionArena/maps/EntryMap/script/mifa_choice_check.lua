-- Single native client. The four-seat fixture below owns its three additional units locally.
local Check={}

function Check.start(ctx)
    local c,g,v,ai=ctx.combat,ctx.growth,ctx.choice_view,ctx.enemies
    local phases,cases,failed,history=0,0,0,{}
    local hero
    local function wait(n) for _=1,n do coroutine.yield() end end
    local function until_true(fn,n,msg)
        for i=1,n do if fn() then return end; wait(1) end
        assert(fn(),msg)
    end
    local function check(name,ok,detail)
        cases=cases+1
        if not ok then failed=failed+1 end
        ctx.record('CARD_CASE',('name=%s pass=%d %s'):format(name,ok and 1 or 0,detail or ''))
    end
    local function phase(name)
        if phases>0 then ctx.reset() end
        phases=phases+1
        hero=assert(c.hero(1))
        history={}
        ctx.record('CARD_PHASE','name='..name)
    end
    local function capture(name)
        if arg.lua_mifa_capture=='yes' then
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures','choice_'..ctx.run..'_'..name,1600,900)
        end
    end
    local function point(actor)
        local p=actor.unit:get_point()
        return p:get_x(),p:get_y()
    end
    local function spawn(kind,x,y,hp)
        return assert(ai.spawn(x,y,{kind=kind,fixture=true,stationary=true,hp=hp}))
    end
    local function near(a,b) return math.abs(a-b)<0.015 end
    local function reward(n)
        local hx,hy=point(hero)
        for i=1,n do
            local mob=spawn(i==1 and 'EN_001' or 'EN_005',hx,hy)
            mob.unit:kill_by(hero.unit)
        end
        until_true(g.paused,12,'no choice batch after actual pickups')
    end
    local function choose(index,physical)
        local s=g.choice_state(1)
        assert(s.active and not s.submitted,'local reward unavailable')
        ctx.record('CARD_INPUT_READY',('index=%d option=%s path=%s'):format(index,s.choices[index].id,physical and 'mouse' or 'native_button'))
        if not physical then
            -- Let newly built native controls attach to the HUD before addressing their engine path.
            wait(5)
            assert(v.test_native_click(index),'native card button unavailable')
        end
        until_true(function()
            local current=g.choice_state(1)
            return not current.active or current.submitted or current.batch_id~=s.batch_id
        end,physical and 420 or 35,'card click did not settle')
        local accepted=false
        for _,r in ipairs(history) do
            if r.event=='CHOICE_INPUT_SYNC' and r.batch==s.batch_id and r.source=='1'
                and r.option==s.choices[index].id and r.accepted=='1' and r.origin=='ui' then
                accepted=true
            end
        end
        assert(accepted,'missing accepted input from the selected card')
        return s
    end
    local function named_event(name)
        local list={}
        for _,r in ipairs(history) do if r.event==name then list[#list+1]=r end end
        return list
    end
    local function tangible_hit(distance,label)
        local x,y=point(hero)
        local target=spawn('EN_001',x+distance,y,200)
        local start=ctx.tick()
        local shot=assert(c.cast(hero,target))
        until_true(function() return target.hits>0 end,30,'missing '..label..' contact')
        local ticks=ctx.tick()-start
        local damage=200-target.unit:get_hp()
        ctx.record('CARD_PROBE',('label=%s cast=%d ticks=%d damage=%.4f scale=%.5f radius=%.5f distance=%d')
            :format(label,shot.id,ticks,damage,shot.stats.projectile_scale,shot.radius,distance))
        c.remove(target,'probe_finished')
        return ticks,damage,shot
    end
    local function clear_encounter()
        c.set_autocast(false)
        ai.set_spawning(false)
        ai.set_ai(false)
        for _,mob in ipairs(c.enemies()) do c.remove(mob,'probe_setup') end
        wait(2)
    end
    local function strong(physical)
        phase(physical and 'mouse_click' or 'natural_strong')
        ai.set_spawning(true); ai.set_ai(true); c.set_autocast(true)
        for i=1,1100 do
            if g.paused() then break end
            local orb=i%5==0 and g.orbs()[1]
            if orb then hero.unit:move_to_pos(ctx.point(orb.x,orb.y)) end
            wait(1)
        end
        assert(g.paused(),'normal combat did not produce cards')
        local s=g.choice_state(1)
        check('normal_level_opens_three',g.state().level==2 and #s.choices==3 and
            s.choices[1].id=='UG_006' and s.choices[2].id=='UG_007' and s.choices[3].id=='UG_008')
        local tick,x,y=ctx.tick(),point(hero)
        local hp=hero.unit:get_hp()
        local moving={}
        for _,mob in ipairs(c.enemies()) do local mx,my=point(mob); moving[#moving+1]={mob,mx,my} end
        ctx.set_local_key('W',true,'injected')
        wait(12)
        capture('three')
        ctx.set_local_key('W',false,'injected')
        local nx,ny=point(hero)
        local still=near(nx,x) and near(ny,y)
        for _,a in ipairs(moving) do local mx,my=point(a[1]); still=still and near(mx,a[2]) and near(my,a[3]) end
        check('world_frozen',#moving>0 and still and ctx.tick()==tick and hero.unit:get_hp()==hp and g.choice_state(1).remaining_ticks<s.remaining_ticks)
        -- Stop the fixture's director before resuming so the very next spell can be measured.
        c.set_autocast(false)
        choose(1,physical)
        until_true(function() return ctx.tick()>tick end,4,'combat did not resume')
        clear_encounter()
        local _,damage=tangible_hit(180,'power')
        check('strong_next_hit',near(s.choices[1].before,10) and near(s.choices[1].after,damage) and near(damage,11))
        wait(18)
        local displayed=v.inspect()
        local message=displayed.confirmation or ''
        check('local_award_confirmation',displayed.confirmation_visible and type(message)=='string'
            and message:find('强术',1,true) and message:find('11',1,true))
        capture('applied')
        wait(9)
    end
    local function area()
        phase('size')
        local baseline,base_damage,old=tangible_hit(102,'size_before')
        reward(2)
        local s=choose(2)
        wait(2)
        local upgraded,damage,now=tangible_hit(102,'size_after')
        check('size_changes_contact',baseline==2 and upgraded==1 and near(old.radius,40) and near(now.radius,44.8)
            and near(damage,base_damage) and near(s.choices[2].after,now.radius))
        check('size_changes_visual',near(now.stats.projectile_scale/old.stats.projectile_scale,1.12)
            and near(now.stats.impact_scale/old.stats.impact_scale,1.12) and c.spell_stats(hero).cast_range==1250)
    end
    local function cadence(label)
        local x,y=point(hero)
        local target=spawn('EN_001',x+220,y,5000)
        local since=#named_event('CAST_COMMITTED')
        c.set_autocast(true)
        wait(240)
        c.set_autocast(false)
        local casts=named_event('CAST_COMMITTED')
        local first,last=casts[since+1],casts[#casts]
        assert(first and last,'missing cadence samples')
        local count=#casts-since
        local interval=(last.tick-first.tick)/(count-1)
        ctx.record('CARD_CADENCE',('label=%s shots=%d first=%d last=%d interval=%.5f'):format(label,count,first.tick,last.tick,interval))
        c.remove(target,'probe_finished')
        wait(3)
        return interval
    end
    local function haste()
        phase('speed')
        local before=cadence('before')
        reward(2)
        local s=choose(3)
        wait(2)
        local after=cadence('after')
        check('speed_real_interval',near(before,20) and math.abs(after-20/1.09)<0.12
            and near(s.choices[3].after,1.09) and near(c.spell_stats(hero).damage,10))
    end
    local function seats()
        phase('four_seats')
        local owner=y3.player.get_by_id(1)
        for id=2,4 do
            local unit=assert(y3.unit.create_unit(owner,hero.unit:get_key(),ctx.point(-1700,1500+id*110),0))
            c.register_hero({id=id,unit=unit,player=owner})
        end
        c.set_ghost(c.hero(3),true)
        local hx,hy=point(hero)
        local distant=spawn('EN_001',hx+1050,hy,500)
        assert(ai.spawn(hx,hy-560,{kind='EN_005',fixture=true}))
        ai.set_ai(true)
        until_true(function() return #named_event('SPIT_FIRE')==1 end,80,'missing enemy projectile')
        local bolt=assert(c.cast(hero,distant))
        reward(5)
        local shot_x,shot_y,baseline_hp=bolt.x,bolt.y,hero.unit:get_hp()
        local s=g.choice_state(1)
        local wrong=g.submit(2,s.round,s.batch_id,s.reward_id,'UG_007','ui')
        local invalid=g.submit(1,s.round,s.batch_id,s.reward_id,'invalid','ui')
        check('reject_wrong_owner_and_option',not wrong and not invalid and not g.choice_state(2).submitted)
        choose(1)
        g.submit(1,s.round,s.batch_id,s.reward_id,'UG_006','ui')
        check('duplicate_once_and_waits',near(c.spell_stats(hero).damage,11) and g.choice_state(1).submitted and g.paused())
        wait(15)
        capture('waiting')
        for seat=2,3 do
            local own=g.choice_state(seat)
            assert(g.submit(seat,own.round,own.batch_id,own.reward_id,own.choices[seat].id,'ui'))
        end
        check('independent_including_ghost',near(c.spell_stats(c.hero(2)).radius,44.8)
            and near(c.spell_stats(c.hero(3)).frequency,1.09) and near(c.spell_stats(c.hero(4)).damage,10))
        c.leave_seat(4,'fixture_leave')
        wait(2)
        assert(v.test_repeat(),'missing prior local click')
        wait(2)
        local next_batch=g.choice_state(1)
        check('leave_unblocks_next_level',next_batch.active and not next_batch.submitted
            and near(c.spell_stats(hero).damage,11) and next_batch.level==3 and next_batch.batch_id~=s.batch_id
            and #g.queue(4)==0 and #ctx.roster()==1)
        local x,y=point(hero)
        local start=ctx.tick()
        local left=next_batch.remaining_ticks
        wait(left-1)
        check('deadline_waits',g.paused() and g.choice_state(1).remaining_ticks==1 and ctx.tick()==start)
        check('in_flight_frozen',not bolt.resolved and near(bolt.x,shot_x) and near(bolt.y,shot_y)
            and distant.unit:get_hp()==500 and hero.unit:get_hp()==baseline_hp and #named_event('SPIT_END')==0)
        wait(3)
        local nx,ny=point(hero)
        check('defaults_and_resumes',not g.paused() and #g.queue(1)==0 and #g.queue(2)==0 and #g.queue(3)==0
            and near(c.spell_stats(hero).damage,12) and near(c.spell_stats(c.hero(2)).damage,11)
            and near(c.spell_stats(c.hero(3)).damage,11) and near(c.spell_stats(c.hero(4)).damage,10)
            and ctx.tick()-start<=3 and near(nx,x) and near(ny,y))
        until_true(function() return distant.hits>0 and #named_event('SPIT_END')>0 end,40,'projectiles did not resume')
        check('in_flight_resumes_once',bolt.resolved and distant.hits==1 and near(distant.unit:get_hp(),490)
            and near(hero.unit:get_hp(),baseline_hp-8) and #named_event('SPIT_FIRE')==1 and #named_event('SPIT_END')==1)
        phase('new_round')
        check('reset_clears_old_build',not g.paused() and not g.submit(1,s.round,s.batch_id,s.reward_id,'UG_006','ui')
            and near(c.spell_stats(hero).damage,10))
    end
    local routine=coroutine.create(function()
        local physical=arg.lua_mifa_clickcard=='yes'
        strong(physical)
        if not physical then area(); haste(); seats() end
    end)
    local timer
    timer=y3.timer.loop(0.05,function()
        local ok,err=coroutine.resume(routine)
        if not ok then failed=failed+1; ctx.record('CARD_ERROR','detail='..tostring(err):gsub('%s','_')) end
        if not ok or coroutine.status(routine)=='dead' then
            timer:remove()
            ctx.record('CARD_END',('cases=%d failures=%d'):format(cases,failed))
            ai.set_spawning(false); ai.set_ai(false); c.set_autocast(false)
            y3.timer.wait(2,function() y3.player.get_by_id(1):exit_game() end)
        end
    end)
    return function(name,detail,round,tick)
        if name=='CAST_COMMITTED' or name=='CHOICE_INPUT_SYNC' or name=='SPIT_FIRE' or name=='SPIT_END' then
            local item={event=name,tick=tick}
            for key,value in detail:gmatch('([%w_]+)=([^%s]+)') do item[key]=value end
            history[#history+1]=item
        end
    end
end
return Check
