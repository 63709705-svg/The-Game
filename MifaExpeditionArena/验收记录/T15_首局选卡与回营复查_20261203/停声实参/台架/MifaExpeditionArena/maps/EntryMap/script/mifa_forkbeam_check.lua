-- Both owners earn the same normal beam. Only P1 takes the fork at the seal reward.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_001'
local function near(a,b)return math.abs(a-b)<.03 end
local function snapshot(ctx,stage,owner,targets)
    if arg.lua_mifa_capture~='yes' then return end
    y3.player.with_local(function(player)
        local function project(actor)
            local p=actor.unit:get_point()
            local q=y3.point.create(p:get_x(),p:get_y(),p:get_z()+42)
            local screen=y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(q.handle))
            return screen:get_x(),screen:get_y()
        end
        local x,y=project(owner)
        for slot,target in ipairs(targets) do
            local tx,ty=project(target)
            local hud=ctx.beam_view.inspect(owner.id,slot)
            local d=('stage=%s viewer=%d slot=%d target=%d width=%.2f height=%.2f x=%.2f y=%.2f tx=%.2f ty=%.2f shown=%d'):
                format(stage,player:get_id(),slot,target.id,y3.ui.get_window_width(),y3.ui.get_window_height(),x,y,tx,ty,hud and hud.visible and 1 or 0)
            if hud then d=d..(' hud_target=%d hud_x=%.2f hud_y=%.2f hud_tx=%.2f hud_ty=%.2f'):format(hud.target,hud.x,hud.y,hud.tx,hud.ty) end
            ctx.record('FORKBEAM_SCREEN',d)
        end
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('forkbeam_%s_p%d_%s'):format(ctx.run,player:get_id(),stage),1280,720)
    end)
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'FORKBEAM',135,function(wait,await,check,owners)
        local combat=ctx.combat
        local owner,peer,ox,oy,spawn=require('mifa_seeking_check').earn_beam_imprint(ctx,wait,await,check,owners,'forkbeam','AU_002')
        local branch,control=combat.spell_stats(owner,SPELL),combat.spell_stats(peer,SPELL)
        check('one_fork',branch.spell_level==1 and control.spell_level==1 and branch.ranks.AU_002==1 and (control.ranks.AU_002 or 0)==0
            and branch.beam_count==2 and near(branch.beam_base_damage,145.6) and near(branch.beam_total_damage,174.72)
            and near(branch.damage,87.36) and near(control.damage,145.6),
            ('owner=1 slots=%d individual=%.2f total=%.2f ordinary=%.2f'):format(branch.beam_count,branch.damage,branch.beam_total_damage,control.damage))
        for _,actor in ipairs(combat.enemies()) do combat.remove(actor,'forkbeam_range_setup') end
        owner.unit:stop();owner.unit:set_point(ctx.point(ox,oy),false)
        peer.unit:stop();peer.unit:set_point(ctx.point(ox-1500,oy),false)
        local walker=spawn(ox+420,oy-560,'EN_001',5000)
        local stay=spawn(ox+432,oy+576,'EN_001',5000)
        local ordinary=spawn(ox-1650,oy-190,'EN_001',5000)
        local function dist()
            local p,q=owner.unit:get_point(),walker.unit:get_point()
            return math.sqrt((q:get_x()-p:get_x())^2+(q:get_y()-p:get_y())^2)
        end
        local function hp(t)return t.unit:get_hp() end
        local function lock(slot)return combat.beam.current(owner,slot) end
        local function control_lock()return combat.beam.current(peer,1) end
        check('field',near(dist(),700) and hp(walker)==5000 and hp(stay)==5000 and hp(ordinary)==5000,
            ('walker=%d stay=%d control=%d start=5000 range=750'):format(walker.id,stay.id,ordinary.id))
        local front={walker,stay}
        wait(10)
        snapshot(ctx,'idle',owner,front)
        wait(5)
        local stamp
        local function step(phase)
            local tick=ctx.tick()
            if tick==stamp then return end
            stamp=tick
            -- Both owners request this spell at the same opportunity; the real spell gate selects valid damage ticks.
            combat.cast_spell(owner,SPELL)
            combat.cast_spell(peer,SPELL)
            local first,second,ref=lock(1),lock(2),control_lock()
            ctx.record('FORKBEAM_STEP',('phase=%s d=%.2f walker_hp=%.2f stay_hp=%.2f control_hp=%.2f a=%d at=%d b=%d bt=%d c=%d ct=%d'):
                format(phase,dist(),hp(walker),hp(stay),hp(ordinary),first and first.id or 0,first and first.target.id or 0,
                    second and second.id or 0,second and second.target.id or 0,ref and ref.id or 0,ref and ref.target.id or 0))
        end
        step('first')
        local first,second,ref=assert(lock(1)),assert(lock(2)),assert(control_lock())
        check('two_targets_same_tick',first~=second and first.target==walker and second.target==stay and ref.target==ordinary
            and not combat.beam.current(peer,2) and near(hp(walker),4912.64) and near(hp(stay),4912.64) and near(hp(ordinary),4854.4),
            ('a=%d b=%d c=%d walker=%d stay=%d ordinary=%d'):format(first.id,second.id,ref.id,walker.id,stay.id,ordinary.id))
        await(function()step('both');return first.pulses==2 and second.pulses==2 end,15,'second pair of pulses missing')
        snapshot(ctx,'both',owner,front)
        await(function()step('both');return first.pulses==3 and second.pulses==3 end,15,'third pair of pulses missing')
        local goal=ctx.point(ox+504,oy-672)
        assert(walker.unit:can_walk_to(walker.unit:get_point(),goal))
        walker.unit:move_to_pos(goal)
        await(function() step('walking_out');return dist()>805 end,60,'living target did not depart')
        walker.unit:stop()
        local start=ctx.tick()
        local held,previous_pulses=hp(walker),second.pulses
        await(function()step('outside');return ctx.tick()>=start+25 end,29,'empty slot hold incomplete')
        check('empty_slot_keeps_share',not lock(1) and lock(2)==second and second.target==stay and ref==control_lock()
            and first.ended=='target_out_of_range' and not first.fx and second.fx and hp(walker)==held and second.pulses>=previous_pulses+2,
            ('old=%d survivor=%d from=%d to=%d lost_target_hp=%.2f survivor_pulses=%d'):format(first.id,second.id,start,ctx.tick(),held,second.pulses))
        snapshot(ctx,'one',owner,front)
        local still=ctx.tick()
        await(function()step('outside');return ctx.tick()>=still+5 end,7,'missing stable frame')
        walker.unit:move_to_pos(ctx.point(ox+420,oy-560))
        await(function()step('returning');return dist()<720 end,60,'living target did not return')
        walker.unit:stop()
        await(function()step('refill');return lock(1) and lock(1).target==walker end,14,'empty slot did not refill')
        local fresh=lock(1)
        check('new_first_lock',fresh.id~=first.id and fresh.target==walker and lock(2)==second and second.target==stay
            and control_lock()==ref and hp(walker)<held,
            ('old=%d fresh=%d preserved=%d ordinary=%d'):format(first.id,fresh.id,second.id,ref.id))
        await(function()step('refill');return fresh.pulses>=2 end,14,'refilled slot stopped firing')
        snapshot(ctx,'refilled',owner,front)
        combat.finish_round()
        owners('finished',function()return not lock(1) and not lock(2) and not control_lock() and not fresh.fx and not second.fx and not ref.fx end)
    end)
end
return Check

