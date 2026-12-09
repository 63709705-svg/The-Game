local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_025'
local function xy(a)local p=a.unit:get_point();return p:get_x(),p:get_y() end
local function capture(ctx,wait,stage,c,freeze)
    if arg.lua_mifa_capture~='yes' then return end
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(pl)
        local g=c and ctx.combat.buzzsaw.inspect(c)
        ctx.record('BUZZSAWCHECK_SCREEN',('stage=%s viewer=%d width=%d height=%d shown=%d age=%d angle=%d x=%.2f y=%.2f bx=%.2f by=%.2f tx=%.2f ty=%.2f lx=%.2f ly=%.2f size=%.2f'):
            format(stage,pl:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),g and g.visible and 1 or 0,
                c and c.age or 0,c and c.angle or 0,g and g.x or 0,g and g.y or 0,g and g.bx or 0,g and g.by or 0,
                g and g.tx or 0,g and g.ty or 0,g and g.lx or 0,g and g.ly or 0,g and g.size or 0))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('buzzsaw_%s_p%d_%s'):format(ctx.run,pl:get_id(),stage),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'BUZZSAWCHECK',190,function(wait,await,check,owners)
        local combat,shared=ctx.combat,require 'mifa_cardinal_check'
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(5);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,70,'battle did not start')
        local one,origin,ox,oy,spawn,_,level_up=shared.field_targets_and_cards(ctx,wait,await,owners,'buzzsaw')
        local two=assert(combat.hero(2))
        local function pt(x,y)return ctx.point(ox+x,oy+y) end
        local function clean()
            for _,t in ipairs(combat.enemies()) do combat.remove(t,'buzz_cleanup') end
            one.unit:stop();one.unit:set_point(origin,false);two.unit:stop();two.unit:set_point(pt(140,160),false)
        end
        local function add(x,y)return spawn(ox+x,oy+y,'EN_001',8000) end
        shared.earn_final_cards(level_up)
        level_up(22,function(id)return id==1 and SPELL or 'SP_023' end);wait(4)
        owners('earned',function(id)return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 1 or 0)
            and (((ctx.growth_view.inspect().build_text or ''):find('追猎轮 1级',1,true)~=nil)==(id==1)) end)
        local function run(phase,turn)
            clean();wait(2)
            local function p(a,b)return turn and pt(-b,a) or pt(a,b) end
            local roles={'lock','near','edge','outside','past','beyond','cross'}
            local ts={add(turn and 310 or 360,0)}
            for i=2,#roles do ts[i]=add(690,260+i*50) end
            if turn then capture(ctx,wait,'idle',nil,false);wait(5) end
            local c=assert(combat.cast_spell(one,SPELL));assert(c.lock==ts[1])
            local last=-1
            await(function()
                if c.age~=last then
                    assert(c.age==last+1,'missing saw sample');last=c.age
                    local hx,hy=xy(one)
                    ctx.record('BUZZSAWCHECK_TRACK',('phase=%s cast=%d age=%d x=%.4f y=%.4f hx=%.4f hy=%.4f angle=%d mode=%s'):
                        format(phase,c.id,c.age,c.x,c.y,hx,hy,c.angle,c.phase))
                    for i,role in ipairs(roles) do
                        local t=ts[i];local x,y=xy(t)
                        ctx.record('BUZZSAWCHECK_SAMPLE',('phase=%s cast=%d age=%d role=%s target=%d x=%.4f y=%.4f hp=%.2f'):
                            format(phase,c.id,c.age,role,t.id,x,y,t.unit:get_hp()))
                    end
                    if c.age==2 then
                        local placements={{138,0},{268,48},{270,49},{turn and 383 or 410,0},{550,0},{215,-67}}
                        for i,q in ipairs(placements) do ts[i+1].unit:set_point(p(q[1],q[2]),false) end
                        if turn then ts[1].unit:set_point(p(330,0),false);one.unit:move_to_pos(pt(-180,0)) end
                    elseif turn and c.age==4 then capture(ctx,wait,'spin',c,true)
                    elseif turn and c.age==6 then ts[7].unit:move_to_pos(p(215,80))
                    elseif turn and c.age==7 then ts[1].unit:set_point(p(330,92),false)
                    elseif turn and c.age==9 then capture(ctx,wait,'dash',c,true) end
                end
                return c.ended~=nil
            end,34,'saw did not reach endpoint')
            check(phase..'_arrived',c.ended=='arrived' and #combat.buzzsaw.instances()==0 and math.abs(c.x-c.ex)<.02
                and math.abs(c.y-c.ey)<.02,'windup=6 overshoot=90')
            check(phase..'_contacts',ts[1].hits==(turn and 0 or 1) and ts[2].hits==1 and ts[3].hits==1
                and ts[4].hits==0 and ts[5].hits==1 and ts[6].hits==0,'edge=48 outside=49')
            if turn then wait(6);capture(ctx,wait,'ended',c,false);wait(6) end
        end
        run('east',false);clean();wait(2)
        level_up(23,function(id)return id==1 and SPELL or 'SP_003' end);wait(4)
        owners('upgraded',function(id)return combat.spell_stats(combat.hero(id),SPELL).spell_level==(id==1 and 2 or 0)
            and (((ctx.growth_view.inspect().build_text or ''):find('追猎轮 2级',1,true)~=nil)==(id==1)) end)
        run('north',true)
        check('no_peer_cast',not combat.cast_spell(two,SPELL),'other=2')
        for i,stage in ipairs({'spin_lost','dash_lost','range_lost','settlement'}) do
            clean();wait(2)
            local target,spare=add(510,0),add(630,0)
            local c=assert(combat.cast_spell(one,SPELL))
            await(function()return c.age==((i==1 or i==3) and 2 or 8) end,15,'interruption age not reached')
            if i==1 then target.unit:kill_by(two.unit)
            elseif i==2 then combat.remove(target,'buzz_lock_removed')
            elseif i==3 then
                target.unit:set_point(pt(801,0),false)
                local x,y=xy(target)
                ctx.record('BUZZSAWCHECK_RANGE',('cast=%d age=%d target=%d x=%.4f y=%.4f'):format(c.id,c.age,target.id,x,y))
            else combat.finish_round() end
            wait(9)
            local expected=({ 'target_lost','target_lost','out_of_range','round_ended' })[i]
            check(stage,c.ended==expected and (i~=3 or c.age==3) and c.hits==0 and spare.hits==0
                and #combat.buzzsaw.instances()==0 and combat.buzzsaw.inspect(c)==nil,
                ('cast=%d age=%d spare=%d'):format(c.id,c.age,spare.id))
        end
        owners('view_released',function()return #combat.buzzsaw.instances()==0 end)
    end)
end
return Check
