-- All field and boss systems run on the map clock. This private driver places actors and observes them.
local Check={}
local function pos(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
function Check.start(ctx)
    local natural=ctx.handoff_natural==true
    local visual=ctx.handoff_visual==true
    local audit=natural and require('handoff_restart_audit').watch(ctx)
    local seen={}
    local watch={SPIT_WARN=true,SPIT_FIRE=true,SPIT_END=true,DAMAGE_APPLIED=true,BOSS_SPAWN=true,
        BOSS_FIELD_CLEARED=true,EXPEDITION_BOSS_ENTER=true,BOSS_WARN=true,BOSS_FIRE=true,BOSS_PHASE=true,
        BOSS_THRESHOLD=true,BOSS_DEATH=true,TRAINING_PAYLOAD=true,BOSS_SHOT_END=true,POTION_PICKUP=true}
    local function matching(name,pred)
        local out={}
        for _,r in ipairs(seen[name] or {}) do if not pred or pred(r) then out[#out+1]=r end end
        return out
    end
    local function one(name,k,v)
        return matching(name,function(r)return r[k]==v end)[1]
    end
    local function shot(mark)
        y3.player.with_local(function(p)
            if visual and mark:match('^fan_') then
                local state=ctx.boss.state().attacks
                local warnings=mark:match('^fan_warn')~=nil
                local list=warnings and state.warnings or state.shots
                local function project(x,y)
                    local s=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(ctx.point(x,y).handle))
                    return s:get_x(),s:get_y()
                end
                for _,s in ipairs(list) do
                    if s.group==1 and s.kind=='barrage' then
                        local lines={}
                        for _,side in ipairs({0,1,-1}) do
                            local x,y=s.x-side*s.dy*s.radius,s.y+side*s.dx*s.radius
                            local ax,ay=project(x,y)
                            local bx,by=project(x+s.dx*s.span,y+s.dy*s.span)
                            lines[#lines+1]=('%.2f,%.2f,%.2f,%.2f'):format(ax,ay,bx,by)
                        end
                        ctx.record('HANDOFF_PROJECTION',('mark=%s seat=%d key=%s width=%d height=%d x=%.2f y=%.2f points=%s')
                            :format(mark,p:get_id(),s.key,y3.ui.get_window_width(),y3.ui.get_window_height(),s.x,s.y,table.concat(lines,'|')))
                    end
                end
            end
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('handoff_%s_p%d_%s'):format(ctx.run,p:get_id(),mark),1280,720)
        end)
    end
    require('mifa_native_scenario').start(ctx,'HANDOFF',natural and 1180 or 570,function(wait,await,check,owners)
        local c,e,b=ctx.combat,ctx.enemies,ctx.boss
        owners('camp_ready',function(id)
            return #ctx.roster()==2 and ctx.round_view.inspect().visible and
                (ctx.role_selection.chosen(id) or ctx.role_view.inspect().visible)
        end)
        owners('choose_role',function(id)return ctx.role_selection.chosen(id) or ctx.role_view.test_native_click('CH_001') end)
        await(function()return ctx.training.state(1).can_start end,150,'roles_not_confirmed')
        wait(10)
        await(function()
            if ctx.training.phase()=='battle' then return true end
            y3.player.with_local(function(p) if p:get_id()==1 then ctx.round_view.test_native_click('start') end end)
        end,150,'camp_not_started')
        local h={c.hero(1),c.hero(2)}
        local function place(id,x,y)
            h[id].unit:stop()
            h[id].unit:set_point(ctx.point(x,y),false)
        end
        e.set_spawning(false)
        e.set_ai(false)
        c.set_autocast(false)
        place(1,natural and -639 or -254,-2488)
        place(2,-1166,-2632)
        wait(4)
        if natural and not ctx.handoff_quick_choices then
            check('ordinary_departure',ctx.tick()<25 and ctx.training.phase()=='battle')
            while ctx.tick()<9565 do
                if ctx.tick()%1000==0 then ctx.record('HANDOFF_CLOCK','from_start=1 sample='..ctx.tick()) end
                wait(1)
            end
        end
        local a1,err=e.spawn(-902,-2488,{kind='EN_005',fixture=true})
        assert(a1,tostring(err))
        local a2,err2=e.spawn(-518,-2632,{kind='EN_012',fixture=true})
        assert(a2,tostring(err2))
        if not natural or ctx.handoff_quick_choices then ctx.boss_window() end
        await(function()return ctx.tick()==9571 end,10,'lock_clock')
        local a,bkey=e.probe_lock(a1,h[1]),e.probe_lock(a2,h[2])
        check('distinct_locks',a~=bkey and one('SPIT_WARN','key',a).target==1 and one('SPIT_WARN','key',bkey).target==2,
            ('a=%s b=%s kind1=%s kind2=%s'):format(a,bkey,a1.kind,a2.kind))
        local first_fan
        local first_fire_tick
        for t=9571,9647 do
            await(function()return ctx.tick()>=t end,5,'field_clock_'..t)
            assert(ctx.tick()==t)
            local lanes=e.visible_lanes()
            local loc={'gone','gone'}
            for _,lane in ipairs(lanes) do loc[lane.dx>0 and 1 or 2]=('%.3f,%.3f'):format(lane.x,lane.y) end
            local x1,y1=pos(h[1])
            local x2,y2=pos(h[2])
            if natural and (t==9591 or t==9599) then
                local sx,sy=pos(a1)
                ctx.record('HANDOFF_LOCK_GEOMETRY',('source_x=%.12f source_y=%.12f target_x=%.12f target_y=%.12f distance=%.12f targetable=%d')
                    :format(sx,sy,x1,y1,math.sqrt((x1-sx)^2+(y1-sy)^2),c.targetable(h[1]) and 1 or 0))
            end
            ctx.record('HANDOFF_FIELD',('a=%s left=%s b=%s right=%s phase=%s x1=%.2f y1=%.2f x2=%.2f y2=%.2f hp1=%.2f hp2=%.2f')
                :format(a,loc[1],bkey,loc[2],ctx.training.phase(),x1,y1,x2,y2,h[1].unit:get_hp(),h[2].unit:get_hp()))
            if t==9599 then
                check('both_flying_9599',one('SPIT_FIRE','key',a).tick==9591 and one('SPIT_FIRE','key',bkey).tick==9591
                    and #lanes==2 and not one('SPIT_END','key',a) and not one('SPIT_END','key',bkey))
                shot('old_flying')
            elseif t==9593 and natural then
                -- Four native six-XP deaths are collected on the next even scan; flights mature at the deadline.
                -- Keep potion pickup away from the P1 impact lane so the health sample remains unambiguous.
                local px,py=pos(h[2])
                for _=1,math.ceil(ctx.growth.state().threshold/6) do
                    local m=assert(e.spawn(px+125,py,{kind='EN_005',fixture=true,stationary=true}))
                    m.unit:kill_by(h[2].unit)
                end
            elseif t==9600 and natural then
                check('boundary_hit_and_reset',one('SPIT_END','key',a).reason=='hit' and one('SPIT_END','key',a).tick==9600
                    and one('SPIT_END','key',bkey).reason=='reset' and one('SPIT_END','key',bkey).tick==9600 and #lanes==0)
                await(function()return ctx.growth.paused() end,6,'no_actual_level_choice')
                assert(ctx.tick()==9600 and ctx.training.phase()=='battle' and not b.state().active)
                wait(12)
                shot('picks_wait')
                local function native_pick(id)
                    y3.player.with_local(function(p)
                        if p:get_id()~=id then return end
                        local state=ctx.growth.choice_state(id)
                        for i,v in ipairs(state.choices or {}) do
                            if v.id~='UG_001' and v.id~='UG_002' then
                                ctx.choice_view.test_native_click(i)
                                return
                            end
                        end
                    end)
                end
                await(function()
                    local state=ctx.growth.choice_state(1)
                    if state.submitted then return true end
                    native_pick(1)
                    return false
                end,60,'P1_waiting_choice')
                wait(24)
                local s2=ctx.growth.choice_state(2)
                check('late_owner_holds_boss',ctx.tick()==9600 and not b.state().active and ctx.training.phase()=='battle' and ctx.growth.paused() and s2.active and not s2.submitted
                    and #matching('BOSS_FIELD_CLEARED')==1)
                native_pick(2)
                await(function()return ctx.training.phase()=='boss' end,35,'P2_choice_not_released')
                assert(#matching('BOSS_SPAWN')==1 and #matching('BOSS_FIELD_CLEARED')==1)
            elseif t==9600 then
                check('both_cleared_9600',one('SPIT_END','key',a).tick==9600 and one('SPIT_END','key',a).reason=='reset'
                    and one('SPIT_END','key',bkey).tick==9600 and one('SPIT_END','key',bkey).reason=='reset' and #lanes==0
                    and ctx.training.phase()=='boss' and b.state().max_hp==4550)
            end
            if t==9608 then shot('entered') end
            local all=matching('BOSS_WARN',function(r)return r.stage==1 and r.group==1 end)
            if #all==3 and not first_fan then
                first_fan=all
                if not visual then shot('fan_warn') end
            end
            if visual and first_fan and t==first_fan[1].tick+12 then shot('fan_warn') end
            if visual and first_fan and t==first_fan[1].tick+20 then shot('fan_warn_late') end
            if first_fan and one('BOSS_FIRE','key',first_fan[1].key) and not first_fire_tick then
                first_fire_tick=ctx.tick()
                if not visual then shot('fan_fire') end
            end
        end
        local expected={natural and 92 or 100,100}
        for _,event in ipairs(matching('POTION_PICKUP',function(r)return r.tick>=9600 and r.tick<=9647 end)) do
            expected[event.player]=expected[event.player]+event.restored
        end
        check('unharmed_at_old_expiry',h[1].unit:get_hp()==expected[1] and h[2].unit:get_hp()==expected[2]
            and (natural or not one('DAMAGE_APPLIED','key',a)) and not one('DAMAGE_APPLIED','key',bkey))
        assert(first_fan,'missing_first_fan')
        await(function()return one('BOSS_FIRE','key',first_fan[1].key) end,100,'first_fire')
        if visual then
            await(function()return ctx.tick()>=first_fan[1].fire_at+8 end,40,'air8')
            shot('fan_fire')
            await(function()return ctx.tick()>=first_fan[1].fire_at+16 end,18,'air16')
            shot('fan_air_late')
            wait(10)
        elseif not first_fire_tick then shot('fan_fire') end
        for _,w in ipairs(first_fan) do
            local f=assert(one('BOSS_FIRE','key',w.key))
            assert(f.tick-w.tick==28 and f.target==w.target and f.id==w.id and f.stage==1)
        end
        check('first_fan',#first_fan==3,'target='..first_fan[1].target..' warned='..first_fan[1].tick..' fired='..first_fan[1].fire_at)
        -- Use legal card effects to shorten this boss-only run. Damage comes from normal automatic casting.
        local actor=b.state().actor
        for seat,hero in ipairs(h) do
            local ranks={}
            for _,card in ipairs({'SP_003','UG_006','UG_008'}) do
                local n=0
                for _=1,5 do
                    local ok=c.apply_upgrade(hero,card)
                    if not ok then break end
                    n=n+1
                end
                ranks[#ranks+1]=card..'/'..n
            end
            local stats=c.spell_stats(hero,'SP_003')
            ctx.record('HANDOFF_BUILD',('seat=%d ranks=%s level=%d damage=%.3f cast_range=%.1f')
                :format(seat,table.concat(ranks,','),stats.spell_level,stats.damage,stats.cast_range))
        end
        local p2,p3,track,fired
        local autostate=false
        local function auto(enabled)
            if autostate~=enabled then c.set_autocast(enabled);autostate=enabled end
        end
        local started=ctx.tick()
        while ctx.training.phase()=='boss' do
            local t=ctx.tick()
            local phase=b.state().phase
            if t-started>9000 then error('boss_fight_timeout') end
            if phase==2 and not p2 then p2=t;shot('p2') end
            if phase==3 and not p3 then p3=t;shot('p3') end
            if phase==2 and not track then
                track=matching('BOSS_WARN',function(r)return r.kind=='tracking' and r.stage==2 end)[1]
                if track then shot('lock_warn') end
            end
            if track and not fired then
                fired=one('BOSS_FIRE','key',track.key)
                if fired then
                    check('phase2_tracking',fired.tick==track.tick+36 and fired.target==track.target and fired.id==track.id,
                        ('key=%s target=%d warned=%d fired=%d'):format(track.key,track.target,track.tick,fired.tick))
                    shot('lock_fire')
                end
            end
            auto(phase~=2 or fired~=nil)
            if t%5==0 then
                local bx,by=pos(actor)
                local angle=(t-started)*.047
                for id=1,2 do
                    local dist=id==1 and 505 or 350
                    local turn=angle+(id-1)*math.pi
                    place(id,bx+math.cos(turn)*dist,by+math.sin(turn)*dist)
                end
            end
            if t%150==0 then ctx.record('HANDOFF_PROGRESS',('phase=%d hp=%.1f hero1=%.1f hero2=%.1f elapsed=%d'):format(phase,
                actor.unit:get_hp(),h[1].unit:get_hp(),h[2].unit:get_hp(),t-started)) end
            wait(1)
        end
        local death=matching('BOSS_DEATH')[1]
        check('real_damage_phases',p2 and p3 and fired and death and #matching('BOSS_PHASE')==2
            and #matching('BOSS_THRESHOLD')==2 and one('DAMAGE_APPLIED','key',death.key))
        await(function()return ctx.training.phase()=='result' end,240,'missing_result_page')
        owners('individual_victory',function(id)
            local state=ctx.training.state(id)
            local page=ctx.round_view.inspect()
            if not (page.visible and page.phase=='result' and state.result and state.result.outcome=='win') then return false end
            ctx.record('HANDOFF_VICTORY',('viewer=%d match=%s outcome=%s reward=%s ticks=%d'):format(id,state.result.match_id,
                state.result.outcome,tostring(state.result.reward),state.result.ticks))
            return true
        end)
        shot('result')
        wait(18)
        if audit then audit.finish(wait,await,check,owners);shot('restarted');wait(20) end
    end)
    return function(kind,detail,_,tick)
        if not watch[kind] then return end
        local r={tick=tick}
        for k,v in (detail or ''):gmatch('([%w_]+)=([^%s]+)') do r[k]=tonumber(v) or v end
        local rows=seen[kind] or {};rows[#rows+1]=r;seen[kind]=rows
    end
end
return Check

