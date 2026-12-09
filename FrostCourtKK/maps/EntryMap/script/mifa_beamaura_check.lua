-- Only the reward clock and target arrangement are fixtures. Damage and area lifetime use the normal spell rules.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_001'
local function xy(a)
    local p=a.unit:get_point()
    return p:get_x(),p:get_y()
end
local function dist(x,y,tx,ty)return math.sqrt((x-tx)^2+(y-ty)^2) end
local function hp(a)return a.unit:get_hp() end
local function near(a,b)return math.abs(a-b)<.035 end
local function image(ctx,stage,owner,target,radius)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(player)
        local x,y=xy(target)
        local function project(px,py)
            local p=ctx.point(px,py)
            local s=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
            return s:get_x(),s:get_y()
        end
        local sx,sy=project(x,y)
        local hud=ctx.beam_view.inspect(owner.id,1)
        local data=('stage=%s viewer=%d width=%.2f height=%.2f wx=%.2f wy=%.2f radius=%.2f sx=%.2f sy=%.2f shown=%d'):
            format(stage,player:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),x,y,radius,sx,sy,hud and hud.aura_visible and 1 or 0)
        if hud and hud.aura_x and hud.aura_y then
            data=data..(' cx=%.2f cy=%.2f rx=%.2f ry=%.2f'):format(hud.aura_x,hud.aura_y,hud.aura_rx,hud.aura_ry)
        end
        ctx.record('BEAMAURA_SCREEN',data)
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('beamaura_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'BEAMAURA',135,function(wait,await,check,owners)
        local combat=ctx.combat
        local owner,peer,ox,oy,spawn=require('mifa_seeking_check').earn_beam_imprint(ctx,wait,await,check,owners,'beamaura','AU_062','SP_003')
        local a,b=combat.spell_stats(owner,SPELL),combat.spell_stats(peer,SPELL)
        check('only_owner_has_domain',a.spell_level==1 and b.spell_level==1 and a.ranks.AU_062==1 and (b.ranks.AU_062 or 0)==0
            and near(a.damage,145.6) and near(b.damage,145.6) and near(a.frequency,2.09) and near(b.frequency,2.09),
            ('owner=1 peer=2 direct=%.2f peer_direct=%.2f'):format(a.damage,b.damage))
        for _,actor in ipairs(combat.enemies()) do combat.remove(actor,'beam_aura_setup') end
        owner.unit:stop();owner.unit:set_point(ctx.point(ox,oy),false)
        peer.unit:stop();peer.unit:set_point(ctx.point(ox-1650,oy),false)
        local target=spawn(ox+420,oy-560,'EN_001',8000)
        local old=spawn(ox+504,oy-672,'EN_001',8000)
        local next_to_goal=spawn(ox,oy-805,'EN_001',8000)
        local ref=spawn(ox-1800,oy+80,'EN_001',8000)
        local ref_side=spawn(ox-1850,oy+80,'EN_001',8000)
        local function lock()return combat.beam.current(owner,1) end
        local function ordinary()return combat.beam.current(peer,1) end
        local function distance_to(other)
            local x,y=xy(target)
            local tx,ty=xy(other)
            return dist(x,y,tx,ty)
        end
        check('target_field',near(distance_to(old),140) and distance_to(next_to_goal)>180 and hp(ref_side)==8000,
            ('direct=%d old=%d ahead=%d peer_direct=%d peer_side=%d peer_side_distance=50 start=8000'):
            format(target.id,old.id,next_to_goal.id,ref.id,ref_side.id))
        wait(12)
        image(ctx,'idle',owner,target,0)
        wait(5)
        local start=ctx.tick()
        local stamp
        local original
        local function step(phase)
            local t=ctx.tick()
            if t==stamp then return end
            stamp=t
            -- Request the spell each active tick. Both owners' normal cast budgets control the actual damage windows.
            combat.cast_spell(owner,SPELL)
            combat.cast_spell(peer,SPELL)
            local active,plain=lock(),ordinary()
            local aura=active and active.aura
            local x,y=xy(target)
            if aura then
                assert(near(aura.x,x) and near(aura.y,y),'area center is not on its target')
                assert(near(aura.radius,math.min(180,60+3*(t-start))),'area grew on the wrong clock')
            end
            assert(plain and plain.target==ref and not plain.aura,'ordinary beam produced a field or changed targets')
            ctx.record('BEAMAURA_STEP',('phase=%s x=%.2f y=%.2f source_dist=%.2f old_dist=%.2f ahead_dist=%.2f active=%d center_x=%.2f center_y=%.2f radius=%.2f age=%d direct_hp=%.2f old_hp=%.2f ahead_hp=%.2f ref_hp=%.2f ref_side_hp=%.2f'):
                format(phase,x,y,dist(ox,oy,x,y),distance_to(old),distance_to(next_to_goal),active and active.id or 0,
                    aura and aura.x or 0,aura and aura.y or 0,aura and aura.radius or 0,aura and aura.age or 0,
                    hp(target),hp(old),hp(next_to_goal),hp(ref),hp(ref_side)))
        end
        step('first')
        original=assert(lock())
        check('first_direct_only',original.target==target and original.aura and near(original.aura.radius,60) and near(hp(target),7854.4)
            and near(hp(ref),7854.4) and hp(old)==8000 and hp(next_to_goal)==8000 and hp(ref_side)==8000,'radius=60 direct=145.60 collateral=0')
        await(function()step('growing');return ctx.tick()>=start+8 end,11,'initial growth missing')
        image(ctx,'small',owner,target,original.aura.radius)
        await(function()step('growing');return original.pulses==3 end,17,'third direct pulse missing')
        check('outer_enemy_initially_safe',hp(old)==8000 and hp(next_to_goal)==8000 and original.aura.radius<140,
            ('old_hp=%.2f radius=%.2f distance=%.2f'):format(hp(old),original.aura.radius,distance_to(old)))
        await(function()step('growing');return original.pulses>=5 and original.aura.radius>=180 end,25,'full-radius pulses missing')
        check('growth_hits_outer_enemy',near(original.aura.radius,180) and near(hp(old),7927.2) and hp(next_to_goal)==8000
            and hp(ref_side)==8000,('old_hp=%.2f ahead_hp=%.2f radius=%.2f'):format(hp(old),hp(next_to_goal),original.aura.radius))
        image(ctx,'full',owner,target,original.aura.radius)
        await(function()step('growing');return original.pulses>=6 end,14,'stable full image missing')
        local corner=ctx.point(ox,oy-690)
        assert(target.unit:can_walk_to(target.unit:get_point(),corner))
        target.unit:move_to_pos(corner)
        await(function()
            step('moving')
            local x,y=xy(target)
            return dist(x,y,ox,oy-690)<19
        end,105,'target did not walk across the area')
        target.unit:stop()
        assert(distance_to(old)>180 and distance_to(next_to_goal)<180)
        local held,pending=hp(old),original.pulses
        local reached=hp(next_to_goal)
        await(function()step('at_corner');return original.pulses>=pending+2 end,25,'new neighborhood did not receive two pulses')
        check('field_moves_with_target',lock()==original and hp(old)==held and near(reached-hp(next_to_goal),72.8) and hp(ref_side)==8000,
            ('old_distance=%.2f ahead_distance=%.2f old_hp=%.2f ahead_hp=%.2f'):format(distance_to(old),distance_to(next_to_goal),held,hp(next_to_goal)))
        image(ctx,'moved',owner,target,original.aura.radius)
        local settled=ctx.tick()
        await(function()step('at_corner');return ctx.tick()>=settled+6 end,8,'missing stable render')
        -- Leave on the bystander's flank. The old straight exit crossed its occupied cell.
        local from=target.unit:get_point()
        local sx,sy=from:get_x(),from:get_y()
        local nx,ny=xy(next_to_goal)
        local exits={{120,-845},{-120,-845},{150,-820},{-150,-820},{170,-795},{-170,-795}}
        local outside
        for i,offset in ipairs(exits) do
            local goal=ctx.point(ox+offset[1],oy+offset[2])
            local gx,gy=goal:get_x(),goal:get_y()
            local dx,dy=gx-sx,gy-sy
            local along=math.max(0,math.min(1,((nx-sx)*dx+(ny-sy)*dy)/(dx*dx+dy*dy)))
            local clearance=dist(nx,ny,sx+along*dx,sy+along*dy)
            if clearance>=64 and dist(ox,oy,gx,gy)>805 and dist(nx,ny,gx,gy)<180 and target.unit:can_walk_to(from,goal) then
                outside=goal
                ctx.record('BEAMAURA_EXIT',('candidate=%d x=%.2f y=%.2f clearance=%.2f'):format(i,gx,gy,clearance))
                break
            end
        end
        assert(outside,'no walkable outside flank near the bystander')
        target.unit:move_to_pos(outside)
        await(function()step('leaving');local x,y=xy(target);return dist(x,y,ox,oy)>805 end,45,'living target did not leave range')
        target.unit:stop()
        local left=ctx.tick()
        local direct,other,nearby=hp(target),hp(old),hp(next_to_goal)
        assert(distance_to(next_to_goal)<180)
        await(function()step('after');return ctx.tick()>=left+26 end,29,'outside hold incomplete')
        check('break_stops_collateral',not lock() and original.ended=='target_out_of_range' and hp(target)==direct and hp(old)==other
            and hp(next_to_goal)==nearby and hp(ref_side)==8000 and ordinary() and not ordinary().aura,
            ('from=%d to=%d direct_hp=%.2f old_hp=%.2f ahead_hp=%.2f neighbor_distance=%.2f'):
            format(left,ctx.tick(),direct,other,nearby,distance_to(next_to_goal)))
        image(ctx,'ended',owner,target,0)
        local quiet=ctx.tick()
        await(function()step('after');return ctx.tick()>=quiet+4 end,7,'missing ended screenshot')
        combat.finish_round()
        owners('finished',function()return not lock() and not ordinary() end)
    end)
end
return Check

