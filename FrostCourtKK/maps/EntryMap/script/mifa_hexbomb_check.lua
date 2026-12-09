local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_009'
local function capture(ctx,wait,stage,g)
    if arg.lua_mifa_capture~='yes' then return end
    ctx.set_test_pause(true);wait(3)
    y3.player.with_local(function(player)
        local visible=0
        local detail=''
        for _,n in ipairs(g and g.nodes or {}) do
            local v=ctx.combat.hexbomb.inspect_view(n)
            if v and v.visible then
                visible=visible+1
                detail=detail..(' n%d_x=%.3f n%d_y=%.3f n%d_age=%d'):format(n.ordinal,v.x,n.ordinal,v.y,n.ordinal,n.age)
            end
        end
        ctx.record('HEXBOMBCHECK_SCREEN',('stage=%s viewer=%d cast=%d visible=%d fx=%d width=%.1f height=%.1f'):
            format(stage,player:get_id(),g and g.id or 0,visible,ctx.combat.hexbomb.fx_count(),y3.ui.get_window_width(),y3.ui.get_window_height())..detail)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('hexbomb_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    wait(2);ctx.set_test_pause(false)
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'HEXBOMBCHECK',220,function(wait,await,check,owners)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local one,_,ox,oy,spawn,pick_cards,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'hexbomb')
        local two=assert(combat.hero(2))
        cards.earn_trail_cards(level_up)
        local function rank(lvl)
            level_up(21+lvl,function()return SPELL end);wait(3)
            owners('hud_'..lvl,function(id)
                local text=ctx.growth_view.inspect().build_text or ''
                return combat.spell_stats(combat.hero(id),SPELL).spell_level==lvl and text:find('抛烬弹 '..lvl..'级',1,true)~=nil
            end)
        end
        local function clear()
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'hexbomb_field') end
        end
        local function scene(owner,phase,facing)
            clear()
            local other=owner==one and two or one
            owner.unit:stop();owner.unit:set_point(ctx.point(ox,oy),false)
            other.unit:stop();other.unit:set_point(ctx.point(ox+50,oy+125),false)
            owner.unit:set_facing(facing,0)
            wait(3)
            local p=owner.unit:get_point()
            local forward=p:get_point_offset_vector(owner.unit:get_facing(),100)
            local x,y=p:get_x(),p:get_y()
            local dx,dy=x-forward:get_x(),y-forward:get_y()
            local norm=math.sqrt(dx*dx+dy*dy);dx,dy=dx/norm,dy/norm
            ctx.record('HEXBOMBCHECK_AIM',('phase=%s source=%d x=%.3f y=%.3f fx=%.3f fy=%.3f facing=%.3f'):
                format(phase,owner.id,x,y,forward:get_x(),forward:get_y(),owner.unit:get_facing()))
            local targets={}
            -- The overlap witness lies in both the first explosion and the bounce, outside the two split blasts.
            local positions={{'base',360,0},{'overlap',497,0},{'bounce',600,0},
                {'left',515.56,155.56},{'right',515.56,-155.56},{'front',-210,0}}
            for _,v in ipairs(positions) do
                local actor=spawn(x+dx*v[2]-dy*v[3],y+dy*v[2]+dx*v[3],'EN_001',8000)
                local at=actor.unit:get_point()
                targets[#targets+1]=actor
                ctx.record('HEXBOMBCHECK_TARGET',('phase=%s role=%s target=%d x=%.3f y=%.3f hp=%.2f'):
                    format(phase,v[1],actor.id,at:get_x(),at:get_y(),actor.unit:get_hp()))
            end
            if phase=='plain1' then wait(4);capture(ctx,wait,'idle') end
            local g=assert(combat.cast_spell(owner,SPELL));local start=ctx.tick()
            local last=-1
            await(function()
                local age=ctx.tick()-start
                if age~=last then
                    assert(age==last+1,'missing arc sample')
                    last=age
                    for _,n in ipairs(g.nodes) do
                        ctx.record('HEXBOMBCHECK_SAMPLE',('phase=%s cast=%d elapsed=%d node=%d age=%d x=%.3f y=%.3f h=%.3f ended=%s'):
                            format(phase,g.id,age,n.ordinal,n.age,n.x,n.y,n.height,n.ended or 'active'))
                    end
                    for _,a in ipairs(targets) do
                        ctx.record('HEXBOMBCHECK_HP',('phase=%s cast=%d elapsed=%d target=%d hp=%.2f'):
                            format(phase,g.id,age,a.id,a.unit:get_hp()))
                    end
                    if age==2 then owner.unit:set_facing((facing+90)%360,0) end
                    if age==3 then ctx.record('HEXBOMBCHECK_TURN',('phase=%s cast=%d facing=%.3f'):
                        format(phase,g.id,owner.unit:get_facing())) end
                    if phase=='plain1' and age==6 then capture(ctx,wait,'throw',g) end
                    if (phase=='bounce' or phase=='split') and age==16 then capture(ctx,wait,phase,g) end
                end
                return g.ended~=nil
            end,40,'flights did not terminate')
            local count=phase=='bounce' and 2 or phase=='split' and 3 or 1
            check('field_'..phase,g.ended=='completed' and g.impacts==count and #g.nodes==count and #combat.hexbomb.instances()==0)
            await(function()return combat.hexbomb.fx_count()==0 end,12,'bomb trails remained')
            if phase=='split' then capture(ctx,wait,'ended',g) end
            clear()
        end
        rank(1);scene(one,'plain1',180)
        rank(2);scene(one,'plain2',270)
        ctx.seek_field_seal()
        cards.break_active_seals(ctx,one,await)
        pick_cards('expansion_imprint','event',function(id)return id==1 and 'AU_077' or 'AU_076' end)
        wait(3)
        local a,b=combat.spell_stats(one,SPELL),combat.spell_stats(two,SPELL)
        check('imprint_ownership',a.ranks.AU_077==1 and (a.ranks.AU_076 or 0)==0 and b.ranks.AU_076==1 and (b.ranks.AU_077 or 0)==0)
        scene(one,'bounce',180)
        scene(two,'split',180)
        local interrupted=assert(combat.cast_spell(two,SPELL))
        await(function()return #interrupted.nodes==3 end,16,'missing split to interrupt')
        wait(2);combat.finish_round()
        check('round_cancel',interrupted.ended=='round_ended' and interrupted.impacts==1 and combat.hexbomb.fx_count()==0)
        wait(12)
        owners('finished',function()return #combat.hexbomb.instances()==0 and combat.hexbomb.fx_count()==0 and not combat.cast_spell(one,SPELL) end)
    end)
end
return Check
