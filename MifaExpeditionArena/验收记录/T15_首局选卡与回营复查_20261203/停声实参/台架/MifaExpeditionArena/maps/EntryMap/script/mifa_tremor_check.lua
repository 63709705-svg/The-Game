local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_024'
local function capture(ctx,wait,stage,c)
    if arg.lua_mifa_capture~='yes' then return end
    local frozen=c and not c.ended
    if frozen then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(p)
        local v=c and ctx.combat.tremor.inspect_view(c)
        local detail=('stage=%s viewer=%d shown=%d'):format(stage,p:get_id(),v and v.visible and 1 or 0)
        if v and v.visible then
            detail=detail..(' id=%d age=%d quake=%d phase=%s cx=%.3f cy=%.3f rx=%.3f ry=%.3f width=%.3f height=%.3f'):
                format(c.id,c.age,v.quake,v.stage,v.cx,v.cy,v.rx,v.ry,v.width,v.height)
        end
        ctx.record('TREMORCHECK_SCREEN',detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('tremor_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
    end)
    if frozen then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'TREMORCHECK',195,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local hero,_,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'tremor')
        cards.earn_final_cards(level_up)
        local peer=assert(combat.hero(2))
        local finished
        for rank=1,2 do
            level_up(21+rank,function(id)return id==1 and SPELL or (rank==1 and 'SP_023' or 'SP_003') end)
            wait(3)
            owners('hud_'..rank,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('碎地潮 '..rank..'级',1,true)~=nil end
                return text:find('碎地潮',1,true)==nil
            end)
            local stats=combat.spell_stats(hero,SPELL)
            assert(stats.spell_level==rank and combat.spell_stats(peer,SPELL).spell_level==0)
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'tremor_setup') end
            local sign=rank==1 and 1 or -1
            peer.unit:stop();peer.unit:set_point(ctx.point(ox-80*sign,oy-115),false)
            local function point(x,y)return ctx.point(ox+sign*(240+x),oy+sign*y) end
            local actors={}
            local function target(role,x,y,expected)
                local p=point(x,y)
                local a=spawn(p:get_x(),p:get_y(),'EN_001',8000)
                actors[#actors+1]={a=a,role=role,count=expected}
                return a
            end
            local anchor=target('anchor',0,0,1)
            target('a_b',45,-60,2);target('a_c',45,60,2)
            target('all',75,0,3);target('b_c',132,0,2)
            target('b_only',155,-118,1);target('c_only',155,118,1)
            target('b_edge',210,-70,1);target('b_out',211,-70,0)
            target('outside',180,190,0)
            local enter=target('enter',142,209,1)
            local leave=target('leave',115,-159,0)
            local enter_goal,leave_goal=point(132,100),point(145,-310)
            for _,m in ipairs({{enter,enter_goal},{leave,leave_goal}}) do
                assert(m[1].unit:can_walk_to(m[1].unit:get_point(),m[2]),'missing native walk route')
                m[1].unit:set_attr('移动速度',400)
            end
            leave.unit:set_attr('移动速度',600)
            local function walk()
                enter.unit:move_to_pos(enter_goal);leave.unit:move_to_pos(leave_goal)
            end
            wait(4)
            if rank==2 then capture(ctx,wait,'idle');wait(3) end
            assert(not combat.cast_spell(peer,SPELL))
            local c=assert(combat.cast_spell(hero,SPELL))
            assert(c.target==anchor)
            local function sample()
                local source=hero.unit:get_point()
                ctx.record('TREMORCHECK_STEP',('id=%d rank=%d age=%d pulses=%d hits=%d hx=%.3f hy=%.3f state=%s'):
                    format(c.id,rank,c.age,c.pulses,c.hits,source:get_x(),source:get_y(),c.ended or 'active'))
                for _,t in ipairs(actors) do
                    local p=t.a.unit:get_point()
                    ctx.record('TREMORCHECK_HP',('id=%d age=%d target=%d role=%s x=%.3f y=%.3f hp=%.2f moving=%d'):
                        format(c.id,c.age,t.a.id,t.role,p:get_x(),p:get_y(),t.a.unit:get_hp(),t.a.unit:is_moving() and 1 or 0))
                end
            end
            sample();walk()
            for age=1,16 do
                await(function()return c.age==age end,7,'missing native tremor step')
                sample()
                if rank==2 and (age==4 or age==9 or age==14) then
                    capture(ctx,wait,'quake'..c.pulses,c)
                    if age<14 then walk() end
                end
            end
            for _,t in ipairs(actors) do
                assert(math.abs(t.a.unit:get_hp()-(8000-t.count*stats.damage))<.05,'wrong native HP for '..t.role)
            end
            check('three_quakes_'..rank,c.ended=='completed' and c.hits==14 and c.pulses==3 and not combat.tremor.current(hero),
                ('id=%d damage=%.3f hits=%d'):format(c.id,stats.damage,c.hits))
            finished=c
        end
        wait(4);capture(ctx,wait,'ended',finished);wait(3)
        local cut=assert(combat.cast_spell(hero,SPELL))
        wait(6);combat.finish_round()
        check('round_cleanup',cut.pulses==1 and cut.ended=='round_ended' and #combat.tremor.instances()==0
            and #combat.enemies()==0 and not combat.cast_spell(hero,SPELL),('id=%d age=%d'):format(cut.id,cut.age))
        owners('finished',function()return not combat.tremor.inspect_view(cut) end)
    end)
end
return Check
