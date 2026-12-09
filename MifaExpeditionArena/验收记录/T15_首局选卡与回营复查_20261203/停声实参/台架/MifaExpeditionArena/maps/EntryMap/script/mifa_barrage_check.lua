local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_019'
local function xy(a)local p=a.unit:get_point();return p:get_x(),p:get_y() end
local function capture(ctx,wait,stage,c,freeze)
    if arg.lua_mifa_capture~='yes' then return end
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local v=c and ctx.combat.barrage.inspect(c)
        local points={}
        for _,m in ipairs(v and v.points or {}) do
            points[#points+1]=('%d,%d,%s,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f'):format(table.unpack(m))
        end
        ctx.record('BARRAGECHECK_SCREEN',('stage=%s viewer=%d width=%d height=%d shown=%d age=%d markers=%s'):
            format(stage,player:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),v and v.visible and 1 or 0,
                c and c.age or 0,#points>0 and table.concat(points,'/') or '-'))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('barrage_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'BARRAGECHECK',180,function(wait,await,check,owners)
        local combat=ctx.combat;local shared=require 'mifa_cardinal_check'
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(5);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,70,'battle did not start')
        local one,origin,ox,oy,spawn,_,level_up=shared.field_targets_and_cards(ctx,wait,await,owners,'barrage')
        local two=assert(combat.hero(2))
        local function clean()
            for _,t in ipairs(combat.enemies()) do combat.remove(t,'barrage_fixture') end
            one.unit:stop();one.unit:set_point(origin,false)
            two.unit:stop();two.unit:set_point(ctx.point(ox+190,oy+165),false)
        end
        local function run(phase,dx,dy,move)
            clean();wait(2)
            local function p(a,b)return ctx.point(ox+dx*a-dy*b,oy+dy*a+dx*b) end
            local roles={'aim','overlap','middle','last','gap','outside','switch'}
            local coords={{135,0},{135,45},{255,-90},{375,90},{195,0},{380,169},{355,-225}}
            local targets={}
            for i,role in ipairs(roles) do
                local pos=p(table.unpack(coords[i]))
                targets[role]=spawn(pos:get_x(),pos:get_y(),'EN_001',8000)
            end
            if move then capture(ctx,wait,'idle',nil,false);wait(4) end
            local c=assert(combat.cast_spell(one,SPELL))
            assert(c.target==targets.aim)
            local last=-1
            await(function()
                local age=c.age
                if age~=last then
                    assert(age==last+1,'missing barrage frame');last=age
                    local hx,hy=xy(one)
                    ctx.record('BARRAGECHECK_TRACK',('phase=%s cast=%d age=%d hx=%.3f hy=%.3f z1=%.2f z2=%.2f z3=%.2f'):
                        format(phase,c.id,age,hx,hy,c.rows[1].height,c.rows[2].height,c.rows[3].height))
                    for _,role in ipairs(roles) do
                        local t=targets[role];local x,y=xy(t)
                        ctx.record('BARRAGECHECK_SAMPLE',('phase=%s cast=%d age=%d role=%s target=%d x=%.3f y=%.3f hp=%.2f'):
                            format(phase,c.id,age,role,t.id,x,y,t.unit:get_hp()))
                    end
                    if move and age==2 then
                        targets.aim.unit:set_point(p(70,-180),false)
                        one.unit:move_to_pos(p(-150,0))
                    elseif move and age==7 then targets.switch.unit:set_point(p(255,0),false)
                    elseif move and age==11 then targets.switch.unit:set_point(p(375,0),false) end
                    if move and age==6 then capture(ctx,wait,'first',c,true)
                    elseif move and age==14 then capture(ctx,wait,'last',c,true) end
                end
                return c.ended~=nil
            end,32,'barrage did not end')
            check(phase..'_rows',c.landed==3 and c.age==18 and c.ended=='expired' and #combat.barrage.instances()==0,'ages=6,10,14')
            check(phase..'_life',targets.aim.hits==(move and 0 or 1) and targets.overlap.hits==1 and targets.middle.hits==1
                and targets.last.hits==1 and targets.switch.hits==(move and 2 or 0) and targets.gap.hits==0
                and targets.outside.hits==0,'gap_and_outside_unchanged=1')
            local prev=targets.last.unit:get_hp();wait(6)
            check(phase..'_released',targets.last.unit:get_hp()==prev and combat.barrage.inspect(c)==nil,'post_expiry_ticks=6')
            if move then capture(ctx,wait,'ended',c,false);wait(6) end
        end
        shared.earn_mesh_cards(level_up)
        level_up(22,function(id)return id==1 and SPELL or 'SP_016' end)
        wait(4)
        owners('earned',function(id)return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 1 or 0)
            and (((ctx.growth_view.inspect().build_text or ''):find('落锥阵 1级',1,true)~=nil)==(id==1)) end)
        run('east',1,0,false)
        clean();wait(2)
        level_up(23,function(id)return id==1 and SPELL or 'SP_003' end)
        wait(4)
        owners('upgraded',function(id)return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 2 or 0)
            and (((ctx.growth_view.inspect().build_text or ''):find('落锥阵 2级',1,true)~=nil)==(id==1)) end)
        run('north',0,1,true)
        check('ownership',not combat.cast_spell(two,SPELL),'other_seat=2')
        clean();wait(2)
        local victim=spawn(ox+150,oy,'EN_001',8000)
        local c=assert(combat.cast_spell(one,SPELL))
        await(function()return c.age==7 end,12,'did not reach first landing')
        local hp=victim.unit:get_hp();combat.finish_round();wait(9)
        check('interrupt_remaining_rows',c.ended=='round_ended' and c.landed==1 and c.age==7 and c.hits==1
            and math.abs(hp-7868)<.025 and victim.hits==1 and not combat.alive(victim) and #combat.barrage.instances()==0,
            ('pending=0 target=%d hp_before_settlement=%.2f hits_after_settlement=%d'):format(victim.id,hp,victim.hits))
        owners('view_released',function()return combat.barrage.inspect(c)==nil end)
    end)
end
return Check
