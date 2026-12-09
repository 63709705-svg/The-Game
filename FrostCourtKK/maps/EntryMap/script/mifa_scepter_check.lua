local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_016'

local function capture(ctx,wait,stage,g)
    if arg.lua_mifa_capture~='yes' then return end
    ctx.set_test_pause(true);wait(3)
    y3.player.with_local(function(viewer)
        local s=ctx.combat.scepter
        local line=g and s.inspect_view(g)
        local details=''
        local count=0
        for i,n in ipairs(g and g.posts or {}) do
            local p=s.inspect_view(n)
            if p and p.visible then
                count=count+1
                details=details..(' p%d_x=%.3f p%d_y=%.3f'):format(i,p.tx,i,p.ty)
            end
        end
        if line and line.visible then
            details=details..(' x=%.3f y=%.3f tx=%.3f ty=%.3f'):format(line.x,line.y,line.tx,line.ty)
        end
        ctx.record('SCEPTERCHECK_SCREEN',('stage=%s viewer=%d posts=%d line=%d width=%.1f height=%.1f'):
            format(stage,viewer:get_id(),count,line and line.visible and 1 or 0,y3.ui.get_window_width(),y3.ui.get_window_height())..details)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('scepter_%s_p%d_%s'):format(ctx.run,viewer:get_id(),stage),1280,720)
    end)
    wait(2);ctx.set_test_pause(false)
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'SCEPTERCHECK',220,function(wait,await,check,owners)
        local c,mesh=ctx.combat,ctx.combat.scepter
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6);owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local cards=require 'mifa_cardinal_check'
        local owner,_,ox,oy,spawn,_,level_up=cards.field_targets_and_cards(ctx,wait,await,owners,'scepter')
        cards.earn_mesh_cards(level_up)
        local function move(h,x,y)
            h.unit:stop();h.unit:set_point(ctx.point(x,y),false)
            local p=h.unit:get_point()
            return p:get_x(),p:get_y()
        end
        -- At level 22 both seats take the new card. At level 23 only the first seat upgrades it.
        level_up(22,function()return SPELL end)
        wait(3)
        local function verify_hud(name,level)
            owners(name,function(id)
                local expected=id==1 and level or 1
                local text=ctx.growth_view.inspect().build_text or ''
                return c.spell_stats(c.hero(id),SPELL).spell_level==expected and text:find('烛桩连阵 '..expected..'级',1,true)~=nil
            end)
        end
        verify_hud('hud1',1)
        local function clear_targets()
            for _,a in ipairs(c.enemies()) do c.remove(a,'scepter_field') end
        end
        local function scene(phase,dx,dy)
            clear_targets()
            move(c.hero(2),ox-560,oy+280)
            local x,y=move(owner,ox-170,oy-190)
            local dist=math.sqrt(dx*dx+dy*dy)
            local ux,uy=dx/dist,dy/dist
            local targets={}
            for _,t in ipairs({{'inside',.48*dist,0},{'edge',.75*dist,30},{'outside',.5*dist,65},{'beyond',dist+70,0}}) do
                local a=spawn(x+ux*t[2]-uy*t[3],y+uy*t[2]+ux*t[3],'EN_001',8000)
                local p=a.unit:get_point()
                targets[#targets+1]=a
                ctx.record('SCEPTERCHECK_TARGET',('phase=%s role=%s target=%d x=%.3f y=%.3f'):format(phase,t[1],a.id,p:get_x(),p:get_y()))
            end
            if phase=='short' then wait(3);capture(ctx,wait,'idle') end
            local g=assert(c.cast_spell(owner,SPELL))
            local function sample(stage)
                for _,a in ipairs(targets) do
                    ctx.record('SCEPTERCHECK_HP',('phase=%s stage=%s cast=%d age=%d pulses=%d target=%d hp=%.3f'):
                        format(phase,stage,g.id,g.age,g.pulses,a.id,a.unit:get_hp()))
                end
            end
            sample('start')
            local ax,ay=owner.unit:get_point():get_x(),owner.unit:get_point():get_y()
            wait(8)
            local bx,by=move(owner,x+dx,y+dy)
            ctx.record('SCEPTERCHECK_POSE',('phase=%s cast=%d ax=%.3f ay=%.3f bx=%.3f by=%.3f'):
                format(phase,g.id,ax,ay,bx,by))
            await(function()return g.link~=nil end,22,'second post did not connect')
            move(owner,x-90,y-95)
            await(function()return g.pulses==3 end,24,'missing three pulses')
            sample('third')
            if phase=='long' then
                capture(ctx,wait,'long',g)
                await(function()return g.ended end,190,'line did not expire')
                capture(ctx,wait,'expired',g)
            else
                if phase=='short' then capture(ctx,wait,'short',g) end
                assert(mesh.remove_endpoint(g,1,'removed') and not mesh.remove_endpoint(g,1,'removed'))
                if phase=='short' then capture(ctx,wait,'removed',g) end
                wait(16);sample('cut')
                assert(mesh.remove_endpoint(g,2,'removed'))
            end
            wait(9);sample('ended')
            check('field_'..phase,g.ended==(phase=='long' and 'expired' or 'removed') and not g.link and #mesh.instances()==0)
            clear_targets()
        end
        scene('rank1',120,0)
        move(owner,ox,oy)
        level_up(23,function(id)return id==1 and SPELL or 'SP_003' end)
        wait(3);verify_hud('hud2',2)
        scene('short',120,0)
        scene('long',360,480)
        -- Run the ordinary idle-field scheduler on both players; each must emit its own complete cast without a target.
        local start=ctx.tick()
        c.set_autocast(true)
        await(function()return #mesh.instances()>=2 end,300,'automatic casts did not place two independent posts')
        c.set_autocast(false)
        local auto=mesh.instances()
        await(function()return auto[1].link and auto[2].link end,25,'automatic pairs did not connect')
        check('natural',#auto==2 and auto[1].source~=auto[2].source and auto[1].distance>0 and auto[2].distance>0,
            ('waited=%d'):format(ctx.tick()-start))
        c.finish_round();wait(12)
        owners('finished',function()return auto[1].ended=='round_ended' and auto[2].ended=='round_ended' and #mesh.instances()==0 end)
    end)
end
return Check
