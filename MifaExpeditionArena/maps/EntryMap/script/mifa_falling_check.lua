-- A fixed landing circle is observed before and after two real units exchange places.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_008'
local function xy(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function capture(ctx,wait,stage,point,radius,cast)
    if arg.lua_mifa_capture~='yes' then return end
    ctx.set_test_pause(true);wait(3)
    y3.player.with_local(function(player)
        local function project(p)
            local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
            return screen:get_x(),screen:get_y()
        end
        local sx,sy=project(point)
        local v=cast and ctx.combat.falling.inspect_view(cast)
        local detail=('stage=%s viewer=%d fx=%d wx=%.2f wy=%.2f radius=%.2f sx=%.2f sy=%.2f width=%.1f height=%.1f hud=%d'):
            format(stage,player:get_id(),ctx.combat.falling.fx_count(),point:get_x(),point:get_y(),radius,sx,sy,
                y3.ui.get_window_width(),y3.ui.get_window_height(),v and v.visible and 1 or 0)
        if v then detail=detail..(' cue=%s cx=%.2f cy=%.2f rx=%.2f ry=%.2f'):format(v.stage,v.cx,v.cy,v.rx,v.ry) end
        ctx.record('FALLINGCHECK_SCREEN',detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('falling_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    wait(2);ctx.set_test_pause(false)
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'FALLINGCHECK',200,function(wait,await,check,owners)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local hero,_,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'falling')
        local peer=assert(combat.hero(2))
        cards.earn_batch_cards(level_up)
        local function rank(level,peer_option)
            level_up(level+21,function(id)return id==1 and SPELL or peer_option end)
            wait(3)
            local stats=combat.spell_stats(hero,SPELL)
            assert(stats.spell_level==level and combat.spell_stats(peer,SPELL).spell_level==0)
            owners('hud_'..level,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('坠辉 '..level..'级',1,true)~=nil end
                return text:find('坠辉',1,true)==nil
            end)
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'falling_setup') end
            return stats
        end
        local function mob(x,y)return spawn(ox+x,oy+y,'EN_001',8000) end
        local function observe(c,phase,roster)
            for _,v in ipairs(roster) do
                local x,y=xy(v[2])
                ctx.record('FALLINGCHECK_SAMPLE',('phase=%s cast=%d age=%d role=%s target=%d x=%.3f y=%.3f hp=%.2f'):
                    format(phase,c.id,c.age,v[1],v[2].id,x,y,v[2].unit:get_hp()))
            end
        end
        local function follow(c,phase,roster,each)
            local age=-1
            await(function()
                if c.age~=age then
                    assert(c.age==age+1,'missing fall age')
                    age=c.age
                    observe(c,phase,roster)
                    if each then each(age) end
                end
                return c.ended~=nil
            end,32,'star did not land')
        end
        local base=rank(1,'SP_012')
        local aim,inside,outside=mob(280,0),mob(365,25),mob(455,5)
        local point=aim.unit:get_point()
        wait(5);capture(ctx,wait,'idle',point,base.radius)
        assert(not combat.cast_spell(peer,SPELL))
        local first=assert(combat.cast_spell(hero,SPELL))
        assert(first.target==aim)
        follow(first,'base',{{'aim',aim},{'inside',inside},{'outside',outside}},function(age)
            if age==5 then capture(ctx,wait,'warning',point,first.radius,first) end
        end)
        check('fixed_impact',first.age==12 and first.ended=='landed' and first.hits==2 and math.abs(aim.unit:get_hp()-(8000-base.damage))<.04
            and aim.unit:get_hp()==inside.unit:get_hp() and outside.unit:get_hp()==8000)
        wait(2);capture(ctx,wait,'impact',point,first.radius,first)
        await(function()return combat.falling.fx_count()==0 end,12,'impact tail not released')
        capture(ctx,wait,'ended',point,first.radius,first)

        local advanced=rank(2,'SP_006')
        local original,newcomer,steady,far=mob(280,0),mob(280,-205),mob(375,40),mob(610,200)
        -- Separate native walk lanes keep the departure and entry paths clear of each other.
        local exit=ctx.point(ox+505,oy)
        local enter=ctx.point(ox+280,oy-45)
        assert(original.unit:can_walk_to(original.unit:get_point(),exit) and newcomer.unit:can_walk_to(newcomer.unit:get_point(),enter),
            'falling fixture walk lanes are obstructed')
        for _,a in ipairs({original,newcomer}) do a.unit:set_attr('移动速度',850) end
        local second=assert(combat.cast_spell(hero,SPELL))
        assert(second.target==original)
        original.unit:move_to_pos(exit);newcomer.unit:move_to_pos(enter)
        follow(second,'exchange',{{'aim',original},{'arriving',newcomer},{'inside',steady},{'outside',far}})
        local tx,ty=xy(original);local nx,ny=xy(newcomer)
        check('entered_and_left',second.ended=='landed' and second.hits==2 and original.unit:get_hp()==8000 and far.unit:get_hp()==8000
            and (tx-second.x)^2+(ty-second.y)^2>second.radius^2 and (nx-second.x)^2+(ny-second.y)^2<second.radius^2
            and math.abs(newcomer.unit:get_hp()-(8000-advanced.damage))<.04 and newcomer.unit:get_hp()==steady.unit:get_hp())
        local cut=assert(combat.cast_spell(hero,SPELL))
        wait(3)
        assert(cut.age>0 and cut.age<12 and not cut.ended)
        combat.finish_round()
        check('round_cancel',cut.ended=='round_ended' and cut.hits==0 and #combat.falling.instances()==0 and combat.falling.fx_count()==0)
        wait(14)
        owners('finished',function()return #combat.falling.instances()==0 and combat.falling.fx_count()==0 and not combat.cast_spell(hero,SPELL) end)
    end)
end
return Check
