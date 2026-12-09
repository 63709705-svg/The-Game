-- Three rounds cover native acquisition, overlapping casts, and cleanup on a fresh build.
local Check={}
function Check.start(ctx)
    local combat,growth,enemies=ctx.combat,ctx.growth,ctx.enemies
    local count=ctx.expected_players
    return require('mifa_native_scenario').start(ctx,'BUILD',310,function(wait,await,check,owners)
        local function place(actor,x,y)
            actor.unit:stop()
            actor.unit:set_point(ctx.point(x,y),false)
        end
        local function mob(kind,x,y,hp)
            for _,p in ipairs({{x,y},{500,-380},{-440,190},{100,-600},{550,480}}) do
                local a=enemies.spawn(p[1],p[2],{fixture=true,stationary=true,kind=kind,hp=hp})
                if a then place(a,x,y);return a end
            end
            error('missing native mob '..kind)
        end
        local function capture(name)
            if arg.lua_mifa_capture=='yes' then
                y3.player.with_local(function(p)
                    if p:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','build_'..ctx.run..'_'..name,1600,900) end
                end)
            end
        end
        local function start(round)
            owners('prepare_'..round,function()
                return ctx.round()==round and #ctx.roster()==count and ctx.round_view.inspect().visible
            end)
            wait(5)
            owners('start_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('start') end)
            await(function() return ctx.training.phase()=='battle' end,75,'battle')
            enemies.set_ai(false);enemies.set_spawning(false);combat.set_autocast(false)
            for id=1,count do
                local b=combat.spell_stats(combat.hero(id))
                assert(#b.slots==1 and b.spell_levels.SP_003==1 and b.spell_levels.SP_007==0
                    and b.spell_levels.SP_013==0 and b.ranks.AU_008==0 and b.ranks.AU_009==0,'old build on restart')
            end
            check('new_round_no_old_objects_'..round,#ctx.area.instances()==0 and ctx.area.fx_count()==0
                and #combat.projectiles()==0 and #growth.orbs()==0 and not growth.paused())
        end
        local function finish_round(round,require_live)
            if require_live then
                local h=combat.hero(1)
                local dummy=mob('EN_001',550,0,400)
                place(h,0,0)
                assert(combat.cast_spell(h,'SP_007') and combat.cast_spell(h,'SP_013',dummy) and combat.cast(h,dummy))
                check('objects_before_terminal',#ctx.area.instances()>=2 and ctx.area.fx_count()>0 and #combat.projectiles()>0)
            end
            local executioner=mob('EN_001',0,-80,999)
            for id=1,count do
                local h=combat.hero(id)
                if combat.alive(h) then
                    place(h,0,0)
                    assert(combat.melee(executioner,h,1000,200),'terminal hit')
                end
            end
            await(function() return ctx.training.phase()=='result' and ctx.training.state(1).can_return end,200,'result '..round)
            check('all_objects_cleared_'..round,#ctx.area.instances()==0 and ctx.area.fx_count()==0
                and #combat.projectiles()==0 and #growth.orbs()==0 and not growth.paused())
            wait(6)
            owners('return_'..round,function(id) return id~=1 or ctx.round_view.test_native_click('return') end)
            await(function() return ctx.training.phase()=='prepare' and ctx.round()==round+1 end,80,'prepare after return')
        end
        local function pick(kind,label,select,wanted_count,image_name)
            await(function() return growth.choice_state(1).kind==kind end,90,'missing '..label)
            wait(6)
            owners('offers_'..label,function(id)
                local s,ui=growth.choice_state(id),ctx.choice_view.inspect()
                if #s.choices~=wanted_count or ui.visible_button_count~=wanted_count or ui.hidden_panel_visible_buttons~=0 then return false end
                local ids={}
                for i,c in ipairs(s.choices) do
                    ids[i]=c.id
                    local icon=require('mifa_spell_icons')[c.id]
                    if icon and (not ui.buttons[i].image_visible or ui.buttons[i].image_id~=icon) then return false end
                end
                ctx.record('BUILD_OFFER',('label=%s seat=%d ids=%s buttons=%d'):format(label,id,table.concat(ids,','),wanted_count))
                return true
            end)
            if image_name then capture(image_name);wait(5) end
            local special=require('mifa_spell_pick_check')
            local learners=special.learners(ctx,select)
            owners('native_pick_'..label,function(id)
                for i,c in ipairs(growth.choice_state(id).choices) do
                    if c.id==select(id) then return ctx.choice_view.test_native_click(i) end
                end
                return false
            end)
            special.complete(ctx,owners,wait,await,label,learners,true)
            await(function() return not growth.paused() end,90,'not resumed '..label)
        end
        local function level_up(level)
            local h=combat.hero(1)
            local st=growth.state()
            assert(st.level==level-1)
            for _=1,math.ceil((st.threshold-st.xp)/6) do mob('EN_005',0,0,10).unit:kill_by(h.unit) end
            local function select(id)
                if level==2 then return 'UG_006' end
                if level==4 then return 'UG_007' end
                if level==6 then return 'UG_008' end
                if level==7 then return 'SP_003' end
                return ((level==3)==(id%2==1)) and 'SP_007' or 'SP_013'
            end
            pick('level','level'..level,select,3,level==3 and 'spells' or nil)
            check('one_team_level_'..level,growth.state().level==level)
        end
        start(1)
        if count==2 then require('mifa_orb_feedback_check').run(ctx,wait,await,check,owners,place,mob) end
        require('mifa_build_pool_check').run(ctx,wait,await,check)
        local h=combat.hero(1)
        place(h,0,0)
        for id=2,count do place(combat.hero(id),-820,150+id*90) end
        for level=2,7 do level_up(level) end
        owners('individual_spell_hud',function(id)
            local b=combat.spell_stats(combat.hero(id))
            local line=ctx.growth_view.inspect().build_text
            return #b.slots==3 and b.spell_levels.SP_003==2 and b.spell_levels.SP_007==1 and b.spell_levels.SP_013==1
                and b.permanent_rank==0 and line:find('3/4',1,true)~=nil and line:find('伏燃印 1级',1,true)~=nil
                and line:find('蚀光涡 1级',1,true)~=nil and line:find('逐影珠 2级',1,true)~=nil
        end)
        await(function() return ctx.seal.state().phase=='active' end,450,'real seals')
        local statues=ctx.seal.state().targets
        for i=1,3 do
            local m=statues[i]
            local a=m.actor
            place(h,m.x-180,m.y)
            if i==1 then
                assert(combat.cast_spell(h,'SP_013',a),'vortex on seal')
                await(function() return a.death_recorded end,145,'vortex did not break the event statue')
            else
                while combat.targetable(a) do
                    local shot=assert(combat.cast(h,a))
                    await(function() return shot.resolved end,12,'orb on seal')
                end
            end
        end
        local function imprint(id)
            if count==1 or id%2==0 then return 'AU_008' end
            return 'AU_009'
        end
        pick('event','imprint',imprint,count>1 and 3 or 2,'reward')
        for id=1,count do assert(combat.spell_stats(combat.hero(id)).ranks[imprint(id)]==1) end
        place(h,0,0)
        local dummy=mob('EN_001',570,0,999)
        local mark=assert(combat.cast_spell(h,'SP_007'))
        local vortex=assert(combat.cast_spell(h,'SP_013',dummy))
        local shot=assert(combat.cast(h,dummy))
        wait(2)
        check('three_live_at_once',#ctx.area.instances()>=2 and #combat.projectiles()>0
            and ctx.area.fx_count()>0 and shot.effect~=nil,('source=%d shot=%s'):format(h.id,shot.key))
        capture('trio')
        wait(5)
        local rear=mob('EN_001',mark.x,mark.y,999)
        ctx.record('BUILD_AUTO_BEGIN','source=1')
        combat.set_autocast(true)
        wait(110)
        combat.set_autocast(false)
        ctx.record('BUILD_AUTO_END','source=1')
        check('automatic_trio_hits',dummy.hits>0 and rear.hits>0 and not dummy.death_recorded)
        finish_round(1,true)
        start(2)
        require('mifa_orb_mod_check').run(ctx,wait,await,check)
        finish_round(2,false)
        start(3)
        require('mifa_area_check').run(ctx,wait,await,check)
        finish_round(3,false)
    end)
end
return Check
