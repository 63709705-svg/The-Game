-- Real two-seat combat and reward paths. Only the range geometry and target HP are fixtures.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_001'
local function near(a,b) return math.abs(a-b)<.04 end
local function xy(actor)
    local point=actor.unit:get_point()
    return point:get_x(),point:get_y()
end
local function distance(a,b)
    local x,y=xy(a)
    local tx,ty=xy(b)
    return math.sqrt((tx-x)^2+(ty-y)^2)
end
local function place(ctx,actor,x,y)
    actor.unit:stop()
    actor.unit:set_point(ctx.point(x,y),false)
end
local function capture(ctx,name,hero,target)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(player)
        local function screen(actor)
            local p=actor.unit:get_point()
            local raised=y3.point.create(p:get_x(),p:get_y(),p:get_z()+42)
            local s=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(raised.handle))
            return s:get_x(),s:get_y()
        end
        local x,y=screen(hero)
        local tx,ty=screen(target)
        local width,height=y3.ui.get_window_width(),y3.ui.get_window_height()
        local drawn=ctx.beam_view and ctx.beam_view.inspect(hero.id)
        local detail=('name=%s viewer=%d target=%d width=%.2f height=%.2f x=%.2f y=%.2f tx=%.2f ty=%.2f'):
            format(name,player:get_id(),target.id,width,height,x,y,tx,ty)
        if drawn and drawn.x and drawn.tx then
            detail=detail..(' hud_x=%.2f hud_y=%.2f hud_tx=%.2f hud_ty=%.2f visible=%d'):
                format(drawn.x,drawn.y,drawn.tx,drawn.ty,drawn.visible and 1 or 0)
        end
        -- Projection is local to this viewport. It never drives gameplay or peer comparisons.
        ctx.record('BEAMCHECK_SCREEN',detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('beam_%s_p%d_%s'):format(ctx.run,player:get_id(),name),1280,720)
    end)
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'BEAMCHECK',135,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function() return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local hero,_,ox,oy,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'beam')
        local peer=assert(combat.hero(2))
        local choices={
            [2]={'UG_006','UG_008'},[3]={'SP_006','SP_006'},[4]={'UG_006','UG_008'},[5]={'SP_006','SP_003'},
            [6]={'SP_011','SP_003'},[7]={'SP_011','SP_007'},[8]={'UG_006','UG_008'},[9]={'SP_011','SP_006'},
            [10]={'SP_006','SP_007'},[11]={'SP_006','SP_006'},[12]={'UG_006','UG_008'},[13]={'SP_003','SP_003'},
            [14]={SPELL,'SP_013'},[15]={SPELL,'SP_003'}
        }
        local function choose(level) level_up(level,function(id)return choices[level][id] end) end
        for level=2,14 do choose(level) end
        local function rank(n)
            local s=combat.spell_stats(hero,SPELL)
            assert(s.spell_level==n and combat.spell_stats(peer,SPELL).spell_level==0)
            owners('hud_'..n,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('引灯束 '..n..'级',1,true)~=nil end
                return text:find('引灯束',1,true)==nil
            end)
            return s
        end
        wait(2)
        local base=rank(1)
        assert(not combat.cast_spell(peer,SPELL))
        place(ctx,peer,ox-1900,oy+1000)
        local function current()return combat.beam.current(hero) end
        local function visual(label,beam,target)
            local x,y=xy(hero)
            local tx,ty=xy(target)
            local angle=math.deg(math.atan(ty-y,tx-x))
            local delta=(beam.angle-angle+180)%360-180
            local d=distance(hero,target)
            check('geometry_'..label,beam==current() and beam.target==target and beam.fx~=nil and near(beam.x,x)
                and near(beam.y,y) and near(beam.tx,tx) and near(beam.ty,ty) and near(beam.length,d) and math.abs(delta)<.03,
                ('id=%d target=%d x=%.2f y=%.2f tx=%.2f ty=%.2f angle=%.3f length=%.2f'):format(beam.id,target.id,x,y,tx,ty,beam.angle,d))
            capture(ctx,label,hero,target)
        end
        local prey=spawn(ox+240,oy+320,'EN_001',math.ceil(2*base.damage)+10)
        local rival=spawn(ox-860,oy-380,'EN_001',18000)
        local first=assert(combat.cast_spell(hero,SPELL))
        assert(first.target==prey and first.pulses==1)
        place(ctx,rival,ox-160,oy-90)
        combat.set_autocast(true)
        wait(2)
        assert(distance(hero,rival)<distance(hero,prey))
        await(function()return first.pulses==2 end,16,'missing second damage interval')
        check('kept_original_target',current()==first and first.target==prey and first.fx~=nil,
            ('id=%d target=%d nearer=%d target_distance=%.2f nearer_distance=%.2f hp=%.2f'):
            format(first.id,prey.id,rival.id,distance(hero,prey),distance(hero,rival),prey.unit:get_hp()))
        wait(2)
        visual('first_lock',first,prey)
        await(function()return prey.death_recorded end,15,'original target did not die')
        check('death_releases',not current() and first.pulses==3 and not first.fx and prey.deaths==1,
            ('id=%d target=%d hp=%.2f hits=%d'):format(first.id,prey.id,prey.unit:get_hp(),prey.hits))
        await(function()return current() and current().target==rival end,15,'next eligible target was not acquired')
        local second=current()
        combat.set_autocast(false)
        wait(8)
        visual('second_lock',second,rival)
        wait(5)
        combat.remove(rival,'removed')
        await(function()return not current() end,2,'removed target retained the beam')
        check('removed_releases',not second.fx and first.pulses==3,('id=%d target=%d'):format(second.id,rival.id))
        choose(15)
        local advanced=rank(2)
        assert(near(advanced.frequency,2.09) and near(advanced.cast_range,750))
        wait(26)
        local runner=spawn(ox+420,oy-560,'EN_001',6000)
        local blocker=spawn(ox-870,oy-440,'EN_001',20000)
        wait(10)
        capture(ctx,'runner_idle',hero,runner)
        wait(5)
        local lock=assert(combat.cast_spell(hero,SPELL))
        assert(lock.target==runner)
        place(ctx,blocker,ox-160,oy-90)
        combat.set_autocast(true)
        await(function()return lock.pulses>=2 end,16,'moving trial did not start pulsing')
        visual('runner_lock',lock,runner)
        wait(5)
        local last_tick
        local function sample(leg)
            local t=ctx.tick()
            if t==last_tick then return end
            last_tick=t
            local live=current()
            local x,y=xy(hero)
            local tx,ty=xy(runner)
            ctx.record('BEAMCHECK_WALK',('leg=%s tracked=%d source=%d target=%d x=%.2f y=%.2f tx=%.2f ty=%.2f distance=%.2f hp=%.2f active=%d active_target=%d'):
                format(leg,lock.id,hero.id,runner.id,x,y,tx,ty,distance(hero,runner),runner.unit:get_hp(),live and live.id or 0,live and live.target.id or 0))
        end
        local goal=ctx.point(ox+504,oy-672)
        assert(runner.unit:can_walk_to(runner.unit:get_point(),goal))
        runner.unit:move_to_pos(goal)
        await(function() sample('out');return distance(hero,runner)>805 end,60,'living enemy did not walk beyond the beam')
        runner.unit:stop()
        local outside=ctx.tick()
        local held=runner.unit:get_hp()
        await(function()sample('outside');return ctx.tick()>=outside+24 end,27,'outside hold incomplete')
        check('outside_no_damage',held==runner.unit:get_hp() and lock.ended and not lock.fx and current() and current().target==blocker,
            ('id=%d target=%d begin=%d finish=%d before=%.2f after=%.2f'):format(lock.id,runner.id,outside,ctx.tick(),held,runner.unit:get_hp()))
        local alternate=assert(current())
        runner.unit:move_to_pos(ctx.point(ox+412.8,oy-550.4))
        await(function()sample('back');return distance(hero,runner)<710 end,60,'living enemy did not walk back')
        runner.unit:stop()
        check('return_keeps_new_lock',current()==alternate and alternate.target==blocker and held==runner.unit:get_hp(),
            ('old=%d active=%d target=%d distance=%.2f hp=%.2f'):format(lock.id,alternate.id,runner.id,distance(hero,runner),runner.unit:get_hp()))
        combat.remove(blocker,'removed')
        await(function()sample('relock');return current() and current().target==runner end,14,'runner failed to obtain a fresh lock')
        local returned=current()
        check('fresh_lock_after_return',returned.id~=lock.id and returned.pulses==1 and runner.unit:get_hp()<held,
            ('old=%d active=%d target=%d before=%.2f after=%.2f'):format(lock.id,returned.id,runner.id,held,runner.unit:get_hp()))
        combat.finish_round()
        owners('finished',function()return not current() and not returned.fx end)
    end)
end
return Check

