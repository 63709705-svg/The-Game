local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_012'
local function xy(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function capture(ctx,wait,name,b)
    if arg.lua_mifa_capture~='yes' then return end
    local frozen=b and not b.ended
    if frozen then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local v=b and ctx.returnblade_view.inspect(b.id)
        local visible=v and v.visible
        local label=('stage=%s viewer=%d shown=%d width=%.2f height=%.2f'):format(name,player:get_id(),
            visible and 1 or 0,y3.ui.get_window_width(),y3.ui.get_window_height())
        if visible then
            label=label..(' id=%d age=%d leg=%d x=%.3f y=%.3f ax=%.3f ay=%.3f bx=%.3f by=%.3f kx=%.3f ky=%.3f'):
                format(b.id,b.age,b.leg,v.x,v.y,v.ax,v.ay,v.bx,v.by,v.kx,v.ky)
        end
        ctx.record('RETURNCHECK_SCREEN',label)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('returnblade_%s_p%d_%s'):format(ctx.run,player:get_id(),name),1280,720)
    end)
    if frozen then wait(2);ctx.set_test_pause(false) end
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'RETURNCHECK',180,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local c=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local field=require('mifa_cardinal_check')
        local hero,origin,ox,oy,spawn,_,level_up=field.field_targets_and_cards(ctx,wait,await,owners,'returnblade')
        local peer=assert(c.hero(2))
        field.earn_batch_cards(level_up)
        local function rank(n,peer_choice)
            level_up(21+n,function(id)return id==1 and SPELL or peer_choice end)
            wait(3)
            owners('hud_'..n,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                if id==1 then return text:find('回弦刃 '..n..'级',1,true)~=nil end
                return text:find('回弦刃',1,true)==nil
            end)
            for _,a in ipairs(c.enemies()) do c.remove(a,'returnblade_range') end
            local st=c.spell_stats(hero,SPELL)
            assert(st.spell_level==n and c.spell_stats(peer,SPELL).spell_level==0)
            return st
        end
        local function target(n,role,x,y)
            local a=spawn(ox+x,oy+y,'EN_001',8000)
            local tx,ty=xy(a)
            ctx.record('RETURNCHECK_TARGET',('rank=%d role=%s target=%d x=%.3f y=%.3f hp=%.2f'):format(n,role,a.id,tx,ty,a.unit:get_hp()))
            return a
        end
        local function follow(b,n,targets,goal)
            local last=-1
            await(function()
                if b.age~=last then
                    assert(b.age==last+1,'missing effective movement sample')
                    last=b.age
                    local hx,hy=xy(hero)
                    ctx.record('RETURNCHECK_PATH',('rank=%d id=%d age=%d leg=%d x=%.3f y=%.3f hx=%.3f hy=%.3f ended=%s'):
                        format(n,b.id,b.age,b.leg,b.x,b.y,hx,hy,b.ended or 'active'))
                    for _,a in ipairs(targets) do
                        local tx,ty=xy(a)
                        ctx.record('RETURNCHECK_HEALTH',('rank=%d age=%d target=%d x=%.3f y=%.3f hp=%.2f'):
                            format(n,b.age,a.id,tx,ty,a.unit:get_hp()))
                    end
                    if goal and (last==4 or last==13) then
                        capture(ctx,wait,last==4 and 'outbound' or 'returning',b)
                        hero.unit:move_to_pos(goal)
                    end
                end
                return b.ended~=nil
            end,55,'blade did not reach its living owner')
            local x,y=xy(hero)
            check('returned_'..n,b.ended=='returned' and not c.returnblade.current(hero) and (b.x-x)^2+(b.y-y)^2<.015,
                ('id=%d age=%d x=%.3f y=%.3f owner_x=%.3f owner_y=%.3f'):format(b.id,b.age,b.x,b.y,x,y))
        end
        local base=rank(1,'SP_008')
        peer.unit:stop();peer.unit:set_point(ctx.point(ox+150,oy-310),false)
        local a=target(1,'first',174,0)
        local aim=target(1,'aim',352,0)
        local off=target(1,'outside',260,200)
        assert(not c.cast_spell(peer,SPELL,aim))
        local first=assert(c.cast_spell(hero,SPELL,aim))
        follow(first,1,{a,aim,off})
        check('static_damage',math.abs(a.unit:get_hp()-(8000-2*base.damage))<.04 and a.unit:get_hp()==aim.unit:get_hp()
            and off.unit:get_hp()==8000,('damage=%.3f first_hp=%.2f aim_hp=%.2f outside_hp=%.2f'):
            format(base.damage,a.unit:get_hp(),aim.unit:get_hp(),off.unit:get_hp()))
        for _,v in ipairs({a,aim,off}) do c.remove(v,'returnblade_rank_reset') end

        local upgraded=rank(2,'SP_006')
        local goal,sign
        for _,s in ipairs({1,-1}) do
            local p=ctx.point(ox,oy+550*s)
            if hero.unit:can_walk_to(origin,p) then goal,sign=p,s;break end
        end
        assert(goal,'missing native lateral route')
        peer.unit:set_point(ctx.point(ox+145,oy-315*sign),false)
        local both=target(2,'both',410,0)
        local out=target(2,'out_only',170,-70*sign)
        local back=target(2,'back_only',145,175*sign)
        local outside=target(2,'outside',100,450*sign)
        wait(5);capture(ctx,wait,'idle');wait(4)
        local second=assert(c.cast_spell(hero,SPELL,both))
        hero.unit:move_to_pos(goal)
        follow(second,2,{both,out,back,outside},goal)
        hero.unit:stop()
        local hx,hy=xy(hero)
        local amount=upgraded.damage
        check('moving_damage',(hx-ox)^2+(hy-oy)^2>130^2 and math.abs(both.unit:get_hp()-(8000-2*amount))<.04
            and math.abs(out.unit:get_hp()-(8000-amount))<.04 and math.abs(back.unit:get_hp()-(8000-amount))<.04
            and outside.unit:get_hp()==8000,('damage=%.3f displacement=%.3f both=%.2f outward=%.2f returning=%.2f outside=%.2f'):
                format(amount,math.sqrt((hx-ox)^2+(hy-oy)^2),both.unit:get_hp(),out.unit:get_hp(),back.unit:get_hp(),outside.unit:get_hp()))
        wait(5);capture(ctx,wait,'ended',second);wait(4)
        local cut=assert(c.cast_spell(hero,SPELL))
        wait(2)
        assert(c.returnblade.current(hero)==cut)
        c.finish_round()
        check('round_cleanup',cut.ended=='round_ended' and #c.returnblade.instances()==0 and #c.enemies()==0
            and not c.cast_spell(hero,SPELL),('id=%d age=%d'):format(cut.id,cut.age))
        wait(4)
        owners('finished',function()return not c.returnblade.current(hero) and not ctx.returnblade_view.inspect(cut.id) end)
    end)
end
return Check
