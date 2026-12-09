-- Short two-seat tuned expedition using normal level rewards and native card buttons.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_018'
local function pick(first,second)
    return function(id) return id==1 and first or (second or first) end
end
local function near(a,b) return math.abs(a-b)<0.03 end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'LAMPFIELD',130,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'normal expedition did not open')
        local hero,origin,ox,oy,spawn,_,level_up=require('mifa_cardinal_check').field_targets_and_cards(ctx,wait,await,owners,'lampfield')
        local partner=assert(combat.hero(2))
        level_up(2,pick('UG_007'))
        level_up(3,pick('SP_006'))
        level_up(4,pick('UG_007'))
        level_up(5,pick('SP_006','SP_003'))
        level_up(6,pick('SP_011','SP_003'))
        level_up(7,pick('SP_011','SP_007'))
        level_up(8,pick('UG_007'))
        level_up(9,pick(SPELL,'SP_006'))
        wait(2)
        local function owned(rank)
            assert(combat.spell_stats(hero,SPELL).spell_level==rank and combat.spell_stats(partner,SPELL).spell_level==0)
            owners('owner_hud_'..rank,function(id)
                local hud=ctx.growth_view.inspect().build_text or ''
                if id==1 then return hud:find('炽灯域 '..rank..'级',1,true)~=nil end
                return hud:find('炽灯域',1,true)==nil
            end)
        end
        owned(1)
        assert(not combat.cast_spell(partner,SPELL))
        local radius=combat.spell_stats(hero,SPELL).radius
        local dx,dy,goal
        for _,delta in ipairs({{520,0},{0,520},{-520,0},{0,-520}}) do
            local pt=ctx.point(ox+delta[1],oy+delta[2])
            if hero.unit:can_walk_to(origin,pt) then dx,dy,goal=delta[1],delta[2],pt;break end
        end
        assert(goal and radius<460 and radius>220,'missing traversable route or radius')
        local stay=spawn(ox,oy)
        local second=spawn(ox+dx,oy+dy)
        local initial_hp=hero.unit:get_hp()
        local act1=assert(combat.cast_spell(hero,SPELL))
        assert(near(stay.unit:get_hp(),749) and near(second.unit:get_hp(),800) and near(hero.unit:get_hp(),initial_hp))
        check('first_center',true,('area=%d source=%d first=%d second=%d x=%.2f y=%.2f radius=%.2f first_hp=%.2f'):
            format(act1.id,hero.id,stay.id,second.id,act1.x,act1.y,act1.radius,stay.unit:get_hp()))
        hero.unit:move_to_pos(goal)
        await(function()
            local pos=hero.unit:get_point()
            return (pos:get_x()-goal:get_x())^2+(pos:get_y()-goal:get_y())^2<50^2
        end,130,'hero did not reach new pulse center')
        hero.unit:stop()
        local moved=hero.unit:get_point()
        local act2=assert(combat.cast_spell(hero,SPELL))
        assert(near(act2.x,moved:get_x()) and near(act2.y,moved:get_y())
            and (act2.x-act1.x)^2+(act2.y-act1.y)^2>radius^2)
        assert(near(stay.unit:get_hp(),749) and near(second.unit:get_hp(),749) and near(hero.unit:get_hp(),initial_hp))
        check('moving_center',true,('area=%d x=%.2f y=%.2f first_hp=%.2f second_hp=%.2f'):
            format(act2.id,act2.x,act2.y,stay.unit:get_hp(),second.unit:get_hp()))
        second.unit:set_point(ctx.point(ox,oy),false)
        local empty=assert(combat.cast_spell(hero,SPELL))
        assert(near(stay.unit:get_hp(),749) and near(second.unit:get_hp(),749))
        check('exit_radius',true,('area=%d target=%d before=749 after=%.2f'):format(empty.id,second.id,second.unit:get_hp()))
        hero.unit:set_point(origin,false)
        level_up(10,pick(SPELL,'SP_007'),function()
            assert(ctx.growth.paused())
            local tick=ctx.tick()
            local hp=stay.unit:get_hp()
            assert(not combat.cast_spell(hero,SPELL),'cast while upgrade UI paused')
            wait(14)
            check('choice_pause',ctx.growth.paused() and ctx.tick()==tick and near(stay.unit:get_hp(),hp),
                ('battle_tick=%d wall_steps=14 target=%d hp=%.2f'):format(tick,stay.id,hp))
        end)
        wait(2)
        owned(2)
        local upgraded=assert(combat.cast_spell(hero,SPELL))
        assert(near(stay.unit:get_hp(),692.9) and near(second.unit:get_hp(),692.9))
        check('rank_two',near(upgraded.damage,56.1),('area=%d first=%d second=%d damage=%.3f hp=%.2f'):
            format(upgraded.id,stay.id,second.id,upgraded.damage,stay.unit:get_hp()))
        assert(combat.leave_seat(hero.id,'lamp_fixture_exit') and not combat.cast_spell(hero,SPELL))
        wait(6)
        check('departed_owner',near(stay.unit:get_hp(),692.9) and near(second.unit:get_hp(),692.9),
            ('owner=%d target=%d hp=%.2f'):format(hero.id,stay.id,stay.unit:get_hp()))
        combat.finish_round()
        wait(14)
        check('owner_leave_and_round_end',#combat.area_instances()==0 and combat.area_fx_count()==0
            and not combat.cast_spell(hero,SPELL) and #combat.enemies()==0,
            ('owner=%d enemies=%d fields=%d fx=%d'):format(hero.id,#combat.enemies(),#combat.area_instances(),combat.area_fx_count()))
        owners('finished',function()return #combat.area_instances()==0 and combat.area_fx_count()==0 end)
    end)
end
return Check

