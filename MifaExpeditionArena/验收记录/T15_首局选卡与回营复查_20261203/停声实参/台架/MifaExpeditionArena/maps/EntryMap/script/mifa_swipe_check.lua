local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_021'
local function capture(ctx,wait,stage,s)
    if arg.lua_mifa_capture~='yes' then return end
    local frozen=s and not s.ended
    if frozen then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(p)
        local v=s and ctx.swipe_view.inspect(s)
        local text=('stage=%s viewer=%d shown=%d'):format(stage,p:get_id(),v and v.visible and 1 or 0)
        if v and v.visible then
            text=text..(' id=%d age=%d x=%.3f y=%.3f tx=%.3f ty=%.3f width=%.3f height=%.3f'):
                format(s.id,s.age,v.x,v.y,v.tx,v.ty,v.width,v.height)
        end
        ctx.record('SWIPECHECK_SCREEN',text)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('swipe_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
    end)
    if frozen then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SWIPECHECK',195,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local c=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local hero,origin,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'swipe')
        local peer=c.hero(2)
        cards.earn_guard_cards(level_up)
        local done
        for rank=1,2 do
            level_up(21+rank,function(id)return id==1 and SPELL or (rank==1 and 'SP_020' or 'SP_003') end)
            wait(3)
            owners('hud_'..rank,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('掠幕斩 '..rank..'级',1,true)~=nil end
                return text:find('掠幕斩',1,true)==nil
            end)
            local st=c.spell_stats(hero,SPELL)
            assert(st.spell_level==rank and c.spell_stats(peer,SPELL).spell_level==0 and not c.cast_spell(peer,SPELL))
            for _,a in ipairs(c.enemies()) do c.remove(a,'swipe_field_setup') end
            peer.unit:stop();peer.unit:set_point(ctx.point(ox-40,oy-235),false)
            local sign=rank==1 and 1 or -1
            local function mapped(d,angle)
                local a=math.rad(angle)
                return ox+sign*d*math.cos(a),oy+sign*d*math.sin(a)
            end
            local function face(direction)
                hero.unit:set_facing(origin:get_angle_with(ctx.point(ox+100*sign*direction,oy)),0)
            end
            hero.unit:stop();hero.unit:set_point(origin,false);face(1)
            local targets={}
            local function at(role,d,angle,expected)
                local x,y=mapped(d,angle)
                local a=spawn(x,y,'EN_001',8000)
                targets[#targets+1]={role=role,actor=a,age=expected}
                return a
            end
            at('first',148,-47.5,1)
            at('first_out',148,-49.5,0)
            local repeat_target=at('repeat_target',96,-24,3)
            at('near',34,-8,5)
            at('radial_in',199,0,5)
            at('radial_edge',200,0,5)
            at('radial_out',201,0,0)
            at('right',151,26,8)
            at('last',148,47.5,10)
            at('last_out',148,49.5,0)
            at('rear',47,180,0)
            wait(5)
            if rank==2 then capture(ctx,wait,'idle');wait(3) end
            local s=assert(c.cast_spell(hero,SPELL))
            local function observe()
                local p=hero.unit:get_point()
                local ahead=p:get_point_offset_vector(hero.unit:get_facing(),100)
                ctx.record('SWIPECHECK_PATH',('id=%d rank=%d age=%d cx=%.4f cy=%.4f angle=%.6f fx=%.4f fy=%.4f hits=%d state=%s'):
                    format(s.id,rank,s.age,s.cx,s.cy,math.deg(s.angle),ahead:get_x()-p:get_x(),ahead:get_y()-p:get_y(),s.hits,s.ended or 'active'))
                for _,t in ipairs(targets) do
                    local tp=t.actor.unit:get_point()
                    ctx.record('SWIPECHECK_HP',('id=%d age=%d role=%s target=%d x=%.4f y=%.4f hp=%.2f'):
                        format(s.id,s.age,t.role,t.actor.id,tp:get_x(),tp:get_y(),t.actor.unit:get_hp()))
                end
            end
            observe()
            for age=1,10 do
                await(function()return s.age==age end,8,'lost native swipe step')
                observe()
                if age==2 and rank==2 then capture(ctx,wait,'leading',s) end
                if age==3 then face(-1) end
                if age==4 then
                    local x,y=mapped(96,26)
                    repeat_target.unit:set_point(ctx.point(x,y),false)
                end
                if age==8 and rank==2 then capture(ctx,wait,'trailing',s) end
            end
            for _,t in ipairs(targets) do
                local hp=8000-(t.age>0 and st.damage or 0)
                assert(math.abs(t.actor.unit:get_hp()-hp)<.04,'incorrect final HP for '..t.role)
            end
            check('native_arc_'..rank,s.hits==7 and s.ended=='completed' and not c.swipe.current(hero),
                ('id=%d hits=%d damage=%.3f age=%d'):format(s.id,s.hits,st.damage,s.age))
            done=s
        end
        wait(4);capture(ctx,wait,'ended',done);wait(3)
        local cut=assert(c.cast_spell(hero,SPELL))
        wait(2)
        c.finish_round()
        check('round_cleanup',cut.ended=='round_ended' and #c.swipe.instances()==0 and #c.enemies()==0
            and not c.cast_spell(hero,SPELL),('id=%d age=%d'):format(cut.id,cut.age))
        owners('finished',function()return not ctx.swipe_view.inspect(cut) end)
    end)
end
return Check
