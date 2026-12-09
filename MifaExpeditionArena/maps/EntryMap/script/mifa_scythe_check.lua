local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_020'
local function pos(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function capture(ctx,wait,stage,c)
    if arg.lua_mifa_capture~='yes' then return end
    ctx.set_test_pause(true);wait(3)
    y3.player.with_local(function(viewer)
        local v=c and ctx.combat.scythe.inspect_view(c)
        local msg=('stage=%s viewer=%d shown=%d width=%.1f height=%.1f'):format(stage,viewer:get_id(),
            v and v.visible and 1 or 0,y3.ui.get_window_width(),y3.ui.get_window_height())
        if v and v.visible then
            msg=msg..(' cast=%d age=%d x=%.3f y=%.3f rx=%.3f ry=%.3f tx=%.3f ty=%.3f'):
                format(c.id,c.age,v.x,v.y,v.rx,v.ry,v.tx,v.ty)
        end
        ctx.record('SCYTHECHECK_SCREEN',msg)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('scythe_%s_p%d_%s'):format(ctx.run,viewer:get_id(),stage),1280,720)
    end)
    wait(2);ctx.set_test_pause(false)
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SCYTHECHECK',220,function(wait,await,check,owners)
        local c,blade=ctx.combat,ctx.combat.scythe
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local hero,origin,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'scythe')
        local peer=c.hero(2)
        cards.earn_guard_cards(level_up)
        local function rank(n)
            hero.unit:stop();hero.unit:set_point(origin,false)
            level_up(21+n,function(id)return (n==1 or id==1) and SPELL or 'SP_003' end)
            wait(3)
            owners('hud'..n,function(id)
                local lv=id==1 and n or 1
                local text=ctx.growth_view.inspect().build_text or ''
                return c.spell_stats(c.hero(id),SPELL).spell_level==lv and text:find('旋镰卫 '..lv..'级',1,true)~=nil
            end)
        end
        local function clear()
            for _,a in ipairs(c.enemies()) do c.remove(a,'scythe_field') end
        end
        local function field(n)
            clear();hero.unit:stop();hero.unit:set_point(origin,false);hero.unit:set_facing(0,0)
            local targets={}
            local function target(role,x,y)
                local a=assert(spawn(x,y,'EN_001',8000))
                targets[#targets+1]={actor=a,role=role}
                return a
            end
            local goal,rider
            if n==1 then
                peer.unit:stop();peer.unit:set_point(ctx.point(ox-360,oy-160),false)
            else
                local dx,dy
                for _,d in ipairs({{1,0},{0,1},{-1,0},{0,-1}}) do
                    local p=ctx.point(ox+d[1]*800,oy+d[2]*800)
                    if hero.unit:can_walk_to(origin,p) then dx,dy,goal=d[1],d[2],p;break end
                end
                assert(goal,'no walkable route')
                peer.unit:stop();peer.unit:set_point(ctx.point(ox+dx*250-dy*430,oy+dy*250+dx*430),false)
                local function side(role,along,cross)target(role,ox+along*dx-cross*dy,oy+along*dy+cross*dx) end
                side('left1',100,210);side('right1',160,-215);side('left2',340,170);side('right2',450,-185)
                side('far',280,490)
            end
            wait(3)
            local p=hero.unit:get_point()
            local q=p:get_point_offset_vector(hero.unit:get_facing(),100)
            local x,y=p:get_x(),p:get_y()
            local dx,dy=q:get_x()-x,q:get_y()-y
            local len=math.sqrt(dx*dx+dy*dy);dx,dy=dx/len,dy/len
            local start=math.atan(dy,dx)
            if n==1 then
                rider=target('rider',x+dx*250,y+dy*250)
                target('side',x-dy*250,y+dx*250)
                target('opposite',x-dx*250,y-dy*250)
                target('inner',x+dx*110,y+dy*110)
                target('outer',x+dx*345,y+dy*345)
                capture(ctx,wait,'idle')
            end
            if goal then hero.unit:move_to_pos(goal) end
            local actual=hero.unit:get_point()
            local forward=actual:get_point_offset_vector(hero.unit:get_facing(),100)
            ctx.record('SCYTHECHECK_FACE',('rank=%d x=%.3f y=%.3f fx=%.3f fy=%.3f'):
                format(n,actual:get_x(),actual:get_y(),forward:get_x(),forward:get_y()))
            local g=assert(c.cast_spell(hero,SPELL))
            local last=-1
            await(function()
                if g.age~=last then
                    assert(g.age==last+1,'missing effective battle tick')
                    last=g.age
                    local hx,hy=pos(hero)
                    ctx.record('SCYTHECHECK_PATH',('rank=%d cast=%d age=%d ox=%.3f oy=%.3f cx=%.3f cy=%.3f x=%.3f y=%.3f angle=%.6f'):
                        format(n,g.id,g.age,hx,hy,g.cx,g.cy,g.x,g.y,g.angle))
                    for _,t in ipairs(targets) do
                        local tx,ty=pos(t.actor)
                        ctx.record('SCYTHECHECK_HP',('rank=%d cast=%d age=%d role=%s target=%d x=%.3f y=%.3f hp=%.3f'):
                            format(n,g.id,g.age,t.role,t.actor.id,tx,ty,t.actor.unit:get_hp()))
                    end
                    if n==1 and last==5 then capture(ctx,wait,'quarter',g) end
                    if n==2 and last==27 then capture(ctx,wait,'moving',g) end
                    if rider and last<60 then
                        local a=start+(last+1)*math.pi/10
                        rider.unit:set_point(ctx.point(x+250*math.cos(a),y+250*math.sin(a)),false)
                    end
                end
                return g.ended~=nil
            end,75,'orbit did not expire')
            hero.unit:stop()
            check('field'..n,last==60 and g.ended=='expired' and #blade.instances()==0)
            if n==2 then capture(ctx,wait,'expired',g) end
            clear()
        end
        rank(1);field(1);rank(2);field(2)
        local start=ctx.tick()
        c.set_autocast(true)
        await(function()return #blade.instances()==2 end,110,'ordinary scheduler did not cast for both seats')
        c.set_autocast(false)
        local auto=blade.instances()
        check('natural',auto[1].source~=auto[2].source,('waited=%d'):format(ctx.tick()-start))
        wait(4);c.finish_round();wait(10)
        owners('finished',function()return auto[1].ended=='round_ended' and auto[2].ended=='round_ended' and #blade.instances()==0 end)
    end)
end
return Check
