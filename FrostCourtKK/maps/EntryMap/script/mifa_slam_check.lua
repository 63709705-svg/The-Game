local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_017'
local function capture(ctx,wait,stage,c)
    if arg.lua_mifa_capture~='yes' then return end
    local frozen=c and not c.ended
    if frozen then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local v=c and ctx.slam_view.inspect(c)
        ctx.record('SLAMCHECK_SCREEN',('stage=%s viewer=%d shown=%d'):format(stage,player:get_id(),v and v.visible and 2 or 0))
        if v and v.visible then
            for i,w in ipairs(v.walls) do
                ctx.record('SLAMCHECK_VIEW',('stage=%s viewer=%d wall=%d age=%d gap=%.3f x=%.3f y=%.3f tx=%.3f ty=%.3f width=%.3f height=%.3f'):
                    format(stage,player:get_id(),i,c.age,c.gap,w.x,w.y,w.tx,w.ty,v.width,v.height))
            end
        end
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('slam_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    if frozen then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SLAMCHECK',195,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local hero,_,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'slam')
        local peer=assert(combat.hero(2))
        cards.earn_mesh_cards(level_up)
        local last_aim,last_group
        for rank=1,2 do
            level_up(21+rank,function(id)return id==1 and SPELL or (rank==1 and 'SP_016' or 'SP_003') end)
            wait(3)
            owners('hud_'..rank,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('夹岩击 '..rank..'级',1,true)~=nil end
                return text:find('夹岩击',1,true)==nil
            end)
            local stats=combat.spell_stats(hero,SPELL)
            assert(stats.spell_level==rank and combat.spell_stats(peer,SPELL).spell_level==0 and not combat.cast_spell(peer,SPELL))
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'slam_field_setup') end
            peer.unit:stop();peer.unit:set_point(ctx.point(ox-55,oy-135),false)
            local cx,cy=ox+225,oy
            local roster={}
            local function place(role,x,y,age)
                local a=spawn(cx+x,cy+y,'EN_001',8000)
                roster[#roster+1]={role=role,actor=a,age=age}
                return a
            end
            local aim=place('seam',0,0,4)
            place('positive',40,138,1)
            place('negative',40,-104,1)
            place('swept',58,80,2)
            place('late',50,-39,3)
            place('length_in',150,75,2)
            place('length_out',151,75,0)
            place('width_in',75,162,1)
            place('width_out',75,163,0)
            local crossing=place('crossing',96,195,2)
            wait(5)
            if rank==2 then capture(ctx,wait,'idle');wait(3) end
            local c=assert(combat.cast_spell(hero,SPELL))
            assert(c.target==aim)
            local function sample()
                ctx.record('SLAMCHECK_PATH',('id=%d rank=%d age=%d gap=%.3f hits=%d state=%s'):
                    format(c.id,rank,c.age,c.gap,c.hits,c.ended or 'active'))
                for _,t in ipairs(roster) do
                    local p=t.actor.unit:get_point()
                    ctx.record('SLAMCHECK_HP',('id=%d age=%d role=%s target=%d x=%.3f y=%.3f hp=%.3f'):
                        format(c.id,c.age,t.role,t.actor.id,p:get_x(),p:get_y(),t.actor.unit:get_hp()))
                end
            end
            sample()
            if rank==2 then capture(ctx,wait,'opened',c) end
            for age=1,4 do
                await(function()return c.age==age end,6,'lost native closure step')
                sample()
                if age==1 then crossing.unit:set_point(ctx.point(cx+96,cy-195),false) end
                if age==2 and rank==2 then capture(ctx,wait,'closing',c) end
            end
            assert(c.ended=='closed' and not combat.slam.current(hero))
            for _,t in ipairs(roster) do
                local expected=8000-(t.age>0 and stats.damage or 0)
                assert(math.abs(t.actor.unit:get_hp()-expected)<.04,'wrong final HP for '..t.role)
            end
            check('closed_'..rank,c.hits==8,('id=%d hits=%d damage=%.3f age=%d'):format(c.id,c.hits,stats.damage,c.age))
            last_aim,last_group=aim,c
        end
        wait(4);capture(ctx,wait,'ended',last_group);wait(3)
        local cut=assert(combat.cast_spell(hero,SPELL))
        wait(1)
        combat.finish_round()
        check('round_cleanup',cut.target==last_aim and cut.ended=='round_ended' and #combat.slam.instances()==0
            and #combat.enemies()==0 and not combat.cast_spell(hero,SPELL),('id=%d age=%d'):format(cut.id,cut.age))
        owners('finished',function()return not ctx.slam_view.inspect(cut) end)
    end)
end
return Check
