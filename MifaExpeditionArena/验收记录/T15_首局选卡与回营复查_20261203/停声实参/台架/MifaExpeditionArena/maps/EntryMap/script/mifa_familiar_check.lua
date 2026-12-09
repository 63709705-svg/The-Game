-- Test the two owners in the ordinary spell, health, progression and cleanup code.
local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_010'
local function xy(actor)
    local p=actor.unit:get_point()
    return p:get_x(),p:get_y()
end
local function capture(ctx,wait,stage,all,freeze)
    if arg.lua_mifa_capture~='yes' then return end
    if freeze then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(p)
        local details={}
        for seat=1,2 do
            local f=all[seat]
            local v=f and ctx.combat.familiar.inspect(f)
            details[#details+1]=('shown%d=%d age%d=%d x%d=%.3f y%d=%.3f'):
                format(seat,v and v.visible and 1 or 0,seat,f and f.age or 0,seat,v and v.x or 0,seat,v and v.y or 0)
        end
        ctx.record('FAMILIARCHECK_SCREEN',('stage=%s viewer=%d width=%d height=%d %s'):
            format(stage,p:get_id(),y3.ui.get_window_width(),y3.ui.get_window_height(),table.concat(details,' ')))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('familiar_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
    end)
    if freeze then wait(2);ctx.set_test_pause(false) end
end
function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'FAMILIARCHECK',190,function(wait,await,check,owners)
        local combat=ctx.combat
        assert(ctx.expected_players==2 and ctx.expanded_spells and combat.familiar)
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not begin')
        local shared=require 'mifa_cardinal_check'
        local one,origin,ox,oy,spawn,_,level_up=shared.field_targets_and_cards(ctx,wait,await,owners,'familiar')
        local two=assert(combat.hero(2))
        shared.earn_batch_cards(level_up)
        level_up(22,function()return SPELL end)
        wait(3)
        owners('both_own',function(id)
            return combat.spell_stats(combat.hero(id),SPELL).spell_level==1 and
                (ctx.growth_view.inspect().build_text or ''):find('巡火偶 1级',1,true)~=nil
        end)
        level_up(23,function(id)return id==1 and SPELL or 'SP_006' end)
        wait(3)
        owners('independent_ranks',function(id)
            local rank=id==1 and 2 or 1
            return combat.spell_stats(combat.hero(id),SPELL).spell_level==rank and
                (ctx.growth_view.inspect().build_text or ''):find('巡火偶 '..rank..'级',1,true)~=nil
        end)
        for _,a in ipairs(combat.enemies()) do combat.remove(a,'familiar_setup') end
        two.unit:set_point(ctx.point(ox+260,oy+250),false)
        local function add(role,x,y)
            local a=spawn(ox+x,oy+y,'EN_001',8000)
            local ax,ay=xy(a)
            ctx.record('FAMILIARCHECK_TARGET',('role=%s target=%d x=%.3f y=%.3f hp=%.2f'):format(role,a.id,ax,ay,a.unit:get_hp()))
            return a
        end
        local a,b,out=add('near_one',-245,72),add('near_two',420,340),add('outside',-675,-670)
        local h1,h2=one.unit:get_hp(),two.unit:get_hp()
        local goal
        for _,d in ipairs({{-200,0},{0,200},{200,0},{0,-200}})do
            local candidate=ctx.point(ox+d[1],oy+d[2])
            if one.unit:can_walk_to(origin,candidate) then goal=candidate;break end
        end
        assert(goal,'no walkable follow line')
        capture(ctx,wait,'idle',{},false);wait(4)
        local pets={assert(combat.cast_spell(one,SPELL)),assert(combat.cast_spell(two,SPELL))}
        local ox1,oy1=xy(one)
        local last=-1
        await(function()
            local age=pets[1].age
            if age~=last then
                assert(age==last+1 and pets[2].age==age,'missing summon step')
                last=age
                for seat,f in ipairs(pets) do
                    local x,y=xy(f.source)
                    ctx.record('FAMILIARCHECK_TRACK',('id=%d source=%d age=%d x=%.3f y=%.3f hx=%.3f hy=%.3f hits=%d'):
                        format(f.id,seat,age,f.x,f.y,x,y,f.hits))
                end
                ctx.record('FAMILIARCHECK_HEALTH',('age=%d a=%.2f b=%.2f outside=%.2f owner1=%.2f owner2=%.2f'):
                    format(age,a.unit:get_hp(),b.unit:get_hp(),out.unit:get_hp(),one.unit:get_hp(),two.unit:get_hp()))
                if age==20 then capture(ctx,wait,'active',pets,true);one.unit:move_to_pos(goal)
                elseif age==48 then one.unit:stop();capture(ctx,wait,'follow',pets,true) end
            end
            return pets[1].ended~=nil
        end,110,'summons did not expire')
        local ox2,oy2=xy(one)
        check('followed',math.sqrt((ox2-ox1)^2+(oy2-oy1)^2)>100,'owner_native_move=1')
        check('independent_damage',pets[1].hits==4 and pets[2].hits==4 and a.hits>0 and b.hits>0
            and out.unit:get_hp()==8000 and one.unit:get_hp()==h1 and two.unit:get_hp()==h2,'outsider_and_heroes_unharmed=1')
        check('lifetimes',last==88 and pets[1].ended=='expired' and pets[2].ended=='expired'
            and not pets[1].body and not pets[2].body and #combat.familiar.instances()==0,'ticks=88')
        wait(4);capture(ctx,wait,'ended',pets,false)
        -- The native screenshot is asynchronous. Keep the expired scene visible through capture.
        wait(6)
        local cut=assert(combat.cast_spell(one,SPELL))
        local remain=assert(combat.cast_spell(two,SPELL))
        wait(3)
        assert(combat.leave_seat(1,'familiar_fixture'))
        check('one_left',cut.ended=='left' and not cut.body and #combat.familiar.instances()==1
            and combat.familiar.current(two)==remain and not combat.cast_spell(one,SPELL),'remaining_source=2')
        await(function()return remain.hits==1 end,26,'remaining owner stopped attacking')
        combat.finish_round()
        check('round_cleanup',remain.ended=='round_ended' and not remain.body and not remain.flash
            and #combat.familiar.instances()==0,'instances=0')
        owners('finished',function()return not combat.familiar.inspect(cut) and not combat.familiar.inspect(remain) end)
    end)
end
return Check
