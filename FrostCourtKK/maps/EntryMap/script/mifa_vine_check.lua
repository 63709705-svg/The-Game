local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_022'
local function xy(a)local p=a.unit:get_point();return p:get_x(),p:get_y() end
local function capture(ctx,wait,stage,plants,freeze)
    if arg.lua_mifa_capture~='yes' then return end
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(player)
        local markers={}
        for seat,v in ipairs(plants) do
            local g=ctx.combat.vine.inspect(v)
            if g and g.visible then
                markers[#markers+1]=('%d,%d,%.2f,%.2f,%.2f,%.2f,%d,%.2f,%.2f,%.2f,%.2f'):
                    format(seat,v.age,g.bx,g.by,g.cx,g.cy,g.target,g.mx or 0,g.my or 0,g.tx or 0,g.ty or 0)
            end
        end
        ctx.record('VINECHECK_SCREEN',('stage=%s viewer=%d width=%d height=%d markers=%s'):
            format(stage,player:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),
                #markers>0 and table.concat(markers,'/') or '-'))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('vine_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'VINECHECK',180,function(wait,await,check,owners)
        local combat,shared=ctx.combat,require 'mifa_cardinal_check'
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(5);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,70,'battle did not start')
        local one,origin,ox,oy,spawn,_,level_up=shared.field_targets_and_cards(ctx,wait,await,owners,'vine')
        local two=assert(combat.hero(2))
        shared.earn_guard_cards(level_up)
        level_up(22,function()return SPELL end)
        wait(4)
        owners('both_earned',function(id)return combat.spell_stats(combat.hero(id),SPELL).spell_level==1
            and (ctx.growth_view.inspect().build_text or ''):find('哨藤 1级',1,true)~=nil end)
        level_up(23,function(id)return id==1 and SPELL or 'SP_003' end)
        wait(4)
        owners('ranks',function(id)local rank=id==1 and 2 or 1
            return combat.spell_stats(combat.hero(id),SPELL).spell_level==rank and
                (ctx.growth_view.inspect().build_text or ''):find('哨藤 '..rank..'级',1,true)~=nil end)
        for _,e in ipairs(combat.enemies()) do combat.remove(e,'vine_fixture') end
        local function pt(x,y)return ctx.point(ox+x,oy+y) end
        one.unit:stop();one.unit:set_point(origin,false);two.unit:stop();two.unit:set_point(pt(600,0),false)
        local function add(x,y)return spawn(ox+x,oy+y,'EN_001',8000) end
        local names={'near','peer','edge','outside'}
        local targets={add(130,0),add(600,105),add(0,300),add(0,-301)}
        wait(3);capture(ctx,wait,'idle',{},false);wait(5)
        local plants={assert(combat.cast_spell(one,SPELL)),assert(combat.cast_spell(two,SPELL))}
        local last=-1
        await(function()
            local age=plants[1].age
            if last~=age then
                assert(age==last+1 and plants[2].age==age,'missing root sample');last=age
                for seat,v in ipairs(plants) do
                    local hx,hy=xy(v.source)
                    ctx.record('VINECHECK_TRACK',('cast=%d owner=%d age=%d x=%.3f y=%.3f hx=%.3f hy=%.3f hp=%.2f hits=%d'):
                        format(v.id,seat,age,v.x,v.y,hx,hy,v.source.unit:get_hp(),v.hits))
                end
                for i,t in ipairs(targets) do
                    local x,y=xy(t)
                    ctx.record('VINECHECK_SAMPLE',('age=%d role=%s target=%d x=%.3f y=%.3f hp=%.2f'):
                        format(age,names[i],t.id,x,y,t.unit:get_hp()))
                end
                if age==15 then
                    capture(ctx,wait,'rooted',plants,true)
                    one.unit:move_to_pos(pt(0,190))
                elseif age==17 then targets[1].unit:set_point(pt(-405,0),false)
                elseif age==30 then capture(ctx,wait,'retarget',plants,true)
                elseif age==32 then targets[3].unit:set_point(pt(0,301),false)
                elseif age==46 then targets[1].unit:set_point(pt(0,-285),false) end
            end
            return plants[1].ended~=nil
        end,115,'rooted plants failed to expire')
        local hx,hy=xy(one)
        check('stable_roots',math.sqrt((hx-ox)^2+(hy-oy)^2)>95 and plants[1].x==ox and plants[1].y==oy,'native_movement=1')
        check('ranked_attacks',plants[1].hits==5 and plants[2].hits==6 and targets[1].hits==4 and targets[2].hits==6
            and targets[3].hits==1 and targets[4].hits==0,'two_independent_casters=1')
        check('expiration',last==100 and plants[1].ended=='expired' and plants[2].ended=='expired'
            and #combat.vine.instances()==0,'lifetime=100')
        wait(6);capture(ctx,wait,'ended',plants,false);wait(6)
        local first=assert(combat.cast_spell(one,SPELL));local peer=assert(combat.cast_spell(two,SPELL))
        wait(3);assert(combat.leave_seat(1,'vine_fixture'))
        check('holder_removed',first.ended=='left' and peer.ended==nil and #combat.vine.instances()==1 and
            not combat.cast_spell(one,SPELL),'surviving_owner=2')
        await(function()return peer.hits==1 end,22,'peer did not keep attacking')
        combat.finish_round();wait(5)
        check('settlement',peer.ended=='round_ended' and peer.age==15 and #combat.vine.instances()==0,'pending=0')
        owners('view_released',function()return combat.vine.inspect(first)==nil and combat.vine.inspect(peer)==nil end)
    end)
end
return Check
