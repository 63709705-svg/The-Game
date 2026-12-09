-- Earn both ranks from real level cards, then measure the blade against native units and HP.
local Check = {save_backend=require('mifa_piercing_check').save_backend}
local SPELL = 'SP_002'
local common = {'UG_006','SP_006','UG_006','SP_013','SP_003','SP_006','UG_006','SP_006',
    'SP_006','SP_006','UG_006','SP_013','SP_013','SP_003','UG_006'}

local function position(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function capture(ctx,stage,owner)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(player)
        local view=ctx.orbit_view.inspect(owner.id)
        local visible=view and view.visible
        local detail=('stage=%s viewer=%d shown=%d width=%.2f height=%.2f'):format(stage,player:get_id(),
            visible and 1 or 0,y3.ui.get_window_width(),y3.ui.get_window_height())
        if visible then
            detail=detail..(' age=%d angle=%.2f x=%.2f y=%.2f tx=%.2f ty=%.2f'):
                format(view.age,view.angle,view.x,view.y,view.tx,view.ty)
        end
        ctx.record('ORBITCHECK_SCREEN',detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('orbit_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'ORBITCHECK',150,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local hero,origin,ox,oy,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'orbit')
        local peer=assert(combat.hero(2))
        for level=2,16 do level_up(level,function()return common[level-1] end) end
        local function rank(level,peer_pick)
            level_up(16+level,function(id)return id==1 and SPELL or peer_pick end)
            wait(3)
            local s=combat.spell_stats(hero,SPELL)
            assert(s.spell_level==level and combat.spell_stats(peer,SPELL).spell_level==0 and not combat.cast_spell(peer,SPELL))
            owners('hud_'..level,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('巡刃环 '..level..'级',1,true)~=nil end
                return text:find('巡刃环',1,true)==nil
            end)
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'orbit_range_setup') end
            return s
        end
        local function target(rank,label,x,y)
            local a=spawn(x,y,'EN_001',8000)
            local tx,ty=position(a)
            ctx.record('ORBITCHECK_TARGET',('rank=%d role=%s id=%d x=%.3f y=%.3f hp=%.2f'):
                format(rank,label,a.id,tx,ty,a.unit:get_hp()))
            return a
        end
        local function follow(blade,level,targets)
            local last=-1
            await(function()
                if blade.age~=last then
                    assert(blade.age==last+1,'missed blade age')
                    last=blade.age
                    local x,y=position(hero)
                    ctx.record('ORBITCHECK_PATH',('rank=%d id=%d age=%d owner_x=%.3f owner_y=%.3f cx=%.3f cy=%.3f angle=%.3f lap=%d'):
                        format(level,blade.id,blade.age,x,y,blade.cx,blade.cy,blade.angle,blade.lap))
                    for _,a in ipairs(targets) do
                        local tx,ty=position(a)
                        ctx.record('ORBITCHECK_HEALTH',('rank=%d age=%d target=%d x=%.3f y=%.3f hp=%.2f'):
                            format(level,blade.age,a.id,tx,ty,a.unit:get_hp()))
                    end
                    if level==2 and (last==5 or last==27) then
                        capture(ctx,last==5 and 'first_turn' or 'second_turn',hero)
                    end
                end
                return blade.ended~=nil
            end,52,'two complete blade turns were not observed')
            check('complete_'..level,last==40 and not combat.orbit.current(hero) and blade.ended=='completed',
                ('cast=%d age=%d angle=%.3f reason=%s'):format(blade.id,blade.age,blade.angle,tostring(blade.ended)))
        end
        local base=rank(1,'SP_011')
        local r=base.radius
        peer.unit:stop()
        peer.unit:set_point(ctx.point(ox-60,oy-320),false)
        local east=target(1,'east',ox+.70*r,oy)
        local north=target(1,'north',ox,oy+.72*r)
        local far=target(1,'outer',ox+r+120,oy+45)
        local static={east,north,far}
        local first=assert(combat.cast_spell(hero,SPELL))
        follow(first,1,static)
        check('static_target_hp',math.abs(east.unit:get_hp()-(8000-2*base.damage))<.04
            and math.abs(north.unit:get_hp()-(8000-2*base.damage))<.04 and far.unit:get_hp()==8000,
            ('damage=%.3f east_hp=%.2f north_hp=%.2f far_hp=%.2f'):format(base.damage,east.unit:get_hp(),north.unit:get_hp(),far.unit:get_hp()))
        for _,a in ipairs(static) do combat.remove(a,'orbit_range_reset') end

        local upgraded=rank(2,'SP_006')
        local dx,dy,goal
        for _,v in ipairs({{1,0},{0,1},{-1,0},{0,-1}}) do
            local p=ctx.point(ox+v[1]*720,oy+v[2]*720)
            if hero.unit:can_walk_to(origin,p) then dx,dy,goal=v[1],v[2],p;break end
        end
        assert(goal,'no walkable native route')
        -- Keep the non-owner close enough to see the same cast, outside the blade's lateral reach.
        peer.unit:set_point(ctx.point(ox-280*dy,oy+280*dx),false)
        local moving={}
        local function beside(label,along,side)
            moving[#moving+1]=target(2,label,ox+along*dx-side*dy,oy+along*dy+side*dx)
        end
        beside('left1',70,105)
        beside('right1',180,-105)
        beside('left2',320,105)
        beside('right2',440,-105)
        beside('outer',200,360)
        ctx.record('ORBITCHECK_ROUTE',('start_x=%.3f start_y=%.3f goal_x=%.3f goal_y=%.3f damage=%.2f radius=%.2f'):
            format(ox,oy,goal:get_x(),goal:get_y(),upgraded.damage,r))
        wait(5)
        capture(ctx,'idle',hero)
        wait(4)
        local begin_x,begin_y=position(hero)
        hero.unit:move_to_pos(goal)
        local second=assert(combat.cast_spell(hero,SPELL))
        follow(second,2,moving)
        hero.unit:stop()
        local end_x,end_y=position(hero)
        local damaged=0
        for i=1,4 do if moving[i].unit:get_hp()<8000 then damaged=damaged+1 end end
        check('moving_target_hp',(end_x-begin_x)^2+(end_y-begin_y)^2>150^2 and damaged>=2 and moving[5].unit:get_hp()==8000,
            ('damage=%.3f distinct=%d displacement=%.2f outside_hp=%.2f'):format(upgraded.damage,damaged,
                math.sqrt((end_x-begin_x)^2+(end_y-begin_y)^2),moving[5].unit:get_hp()))
        wait(6)
        capture(ctx,'ended',hero)
        wait(4)
        local cut=assert(combat.cast_spell(hero,SPELL))
        wait(4)
        assert(combat.orbit.current(hero)==cut)
        combat.finish_round()
        check('round_cleanup',not combat.orbit.current(hero) and cut.ended=='round_ended' and #combat.enemies()==0
            and not combat.cast_spell(hero,SPELL),('id=%d age=%d reason=%s'):format(cut.id,cut.age,tostring(cut.ended)))
        wait(4)
        owners('finished',function()
            local view=ctx.orbit_view.inspect(hero.id)
            return not combat.orbit.current(hero) and not (view and view.visible)
        end)
    end)
end
return Check
