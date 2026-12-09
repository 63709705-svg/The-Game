local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_015'
local function xy(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function chord_control(c)
    local start,finish=c.segments[1],c.segments[#c.segments]
    local dx,dy=finish.tx-start.x,finish.ty-start.y
    local length=math.sqrt(dx*dx+dy*dy)
    local best,bx,by=-1
    for i=2,8 do
        for _,side in ipairs({-44,0,44}) do
            local x=start.x+dx*i/10-side*dy/length
            local y=start.y+dy*i/10+side*dx/length
            local nearest=math.huge
            for _,s in ipairs(c.segments) do
                local k=math.max(0,math.min(1,((x-s.x)*s.dx+(y-s.y)*s.dy)/s.length2))
                nearest=math.min(nearest,(x-s.x-k*s.dx)^2+(y-s.y-k*s.dy)^2)
            end
            if nearest>best then best,bx,by=nearest,x,y end
        end
    end
    return bx,by
end
local function capture(ctx,wait,name,c,freeze)
    if arg.lua_mifa_capture~='yes' then return end
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local v=c and ctx.combat.rockyroad.inspect(c)
        local points={}
        for _,s in ipairs(v and v.segments or {}) do points[#points+1]=('%.2f,%.2f,%.2f,%.2f'):format(table.unpack(s)) end
        ctx.record('ROCKYROADCHECK_SCREEN',('stage=%s viewer=%d width=%d height=%d shown=%d age=%d ax=%.3f ay=%.3f bx=%.3f by=%.3f stones=%d path=%s'):
            format(name,player:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),v and v.visible and 1 or 0,
                c and c.age or 0,v and v.ax or 0,v and v.ay or 0,v and v.bx or 0,v and v.by or 0,v and v.stones or 0,
                #points>0 and table.concat(points,'/') or '-'))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('rockyroad_%s_p%d_%s'):format(ctx.run,player:get_id(),name),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'ROCKYROADCHECK',190,function(wait,await,check,owners)
        local combat=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(5)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,70,'battle did not start')
        local shared=require 'mifa_cardinal_check'
        local one,origin,ox,oy,spawn,_,level_up=shared.field_targets_and_cards(ctx,wait,await,owners,'rockyroad')
        local two=assert(combat.hero(2))
        shared.earn_trail_cards(level_up)
        level_up(22,function(id)return id==1 and SPELL or 'SP_009' end)
        wait(3)
        owners('earned',function(id)
            return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 1 or 0)
                and (((ctx.growth_view.inspect().build_text or ''):find('脊岩径 1级',1,true)~=nil)==(id==1))
        end)
        local function clean()
            for _,a in ipairs(combat.enemies()) do combat.remove(a,'road_fixture') end
            one.unit:stop();one.unit:set_point(origin,false);two.unit:set_point(ctx.point(ox+280,oy+135),false)
        end
        local function target(phase,role,x,y)
            local a=spawn(ox+x,oy+y,'EN_001',8000)
            local ax,ay=xy(a)
            ctx.record('ROCKYROADCHECK_TARGET',('phase=%s role=%s target=%d x=%.3f y=%.3f'):
                format(phase,role,a.id,ax,ay))
            return a
        end
        local function run(phase,turn)
            clean();wait(2)
            local first=target(phase,'first',-27,-13)
            local second=target(phase,'second',610,-350)
            local gap=target(phase,'gap',-490,440)
            local far=target(phase,'far',-155,-145)
            if turn then capture(ctx,wait,'idle',nil,false);wait(5) end
            local c=assert(combat.cast_spell(one,SPELL))
            local last=-1
            await(function()
                if c.age~=last then
                    assert(c.age==last+1,'missing footprint frame')
                    last=c.age
                    local x,y=xy(one)
                    ctx.record('ROCKYROADCHECK_SAMPLE',('phase=%s cast=%d age=%d x=%.3f y=%.3f first=%.2f second=%.2f gap=%.2f far=%.2f p1=%.2f p2=%.2f'):
                        format(phase,c.id,c.age,x,y,first.unit:get_hp(),second.unit:get_hp(),gap.unit:get_hp(),far.unit:get_hp(),
                            one.unit:get_hp(),two.unit:get_hp()))
                    if c.age==(turn and 0 or 6) then one.unit:move_to_pos(ctx.point(ox+165,oy)) end
                    if turn and c.age==12 then one.unit:move_to_pos(ctx.point(ox+165,oy+420)) end
                    if turn and c.age==23 then
                        capture(ctx,wait,'trail',c,true)
                        one.unit:move_to_pos(ctx.point(ox+165,oy+420))
                    end
                    if turn and c.age==37 then capture(ctx,wait,'linger',c,true) end
                    if c.age==27 then
                        local tail=assert(c.segments[#c.segments])
                        second.unit:set_point(ctx.point(tail.tx,tail.ty),false)
                        if turn then
                            local gx,gy=chord_control(c)
                            gap.unit:set_point(ctx.point(gx,gy),false)
                        end
                        local sx,sy=xy(second);local gx,gy=xy(gap)
                        ctx.record('ROCKYROADCHECK_PLACE',('phase=%s age=27 sx=%.3f sy=%.3f gx=%.3f gy=%.3f'):
                            format(phase,sx,sy,gx,gy))
                    end
                end
                return c.ended~=nil
            end,75,'trail did not expire')
            check(phase..'_targets',first.hits>0 and second.hits>0 and gap.hits==0 and far.hits==0 and
                first.hits+second.hits==c.hits,'multiple_targets=1 outside_and_gap_unchanged=1')
            check(phase..'_expiry',c.ended=='expired' and c.age==54 and #combat.rockyroad.instances()==0,'age=54')
            local hp1,hp2=first.unit:get_hp(),second.unit:get_hp()
            wait(9)
            check(phase..'_expired_health',first.unit:get_hp()==hp1 and second.unit:get_hp()==hp2,'post_expiry_ticks=9')
            if turn then capture(ctx,wait,'ended',c,false);wait(6) end
        end
        run('base',false)
        clean();wait(2)
        level_up(23,function(id)return id==1 and SPELL or 'SP_007' end)
        wait(3)
        owners('upgrade',function(id)
            return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 2 or 0)
                and (((ctx.growth_view.inspect().build_text or ''):find('脊岩径 2级',1,true)~=nil)==(id==1))
        end)
        run('turn',true)
        check('other_seat_has_no_road',not combat.cast_spell(two,SPELL),'source=2')
        one.unit:stop()
        local interrupted=assert(combat.cast_spell(one,SPELL))
        one.unit:move_to_pos(origin);wait(4)
        combat.finish_round()
        check('settlement_cleanup',interrupted.age>0 and #interrupted.segments>0 and interrupted.ended=='round_ended'
            and #combat.rockyroad.instances()==0,'pending=0')
        owners('view_released',function()return combat.rockyroad.inspect(interrupted)==nil end)
    end)
end
return Check
