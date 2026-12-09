local Check={save_backend=require('mifa_piercing_check').save_backend}
local SPELL='SP_014'
local function capture(ctx,wait,stage,g)
    if arg.lua_mifa_capture~='yes' then return end
    local frozen=g and not g.ended
    if frozen then ctx.set_test_pause(true);wait(3) end
    y3.player.with_local(function(p)
        local shown=0
        for _,b in ipairs(g and g.blades or {}) do
            local v=ctx.phantom_view.inspect(b)
            if v and v.visible then
                shown=shown+1
                ctx.record('PHANTOMCHECK_VIEW',('stage=%s viewer=%d id=%d blade=%d age=%d x=%.3f y=%.3f tx=%.3f ty=%.3f width=%.3f height=%.3f'):
                    format(stage,p:get_id(),g.id,b.blade,b.age,v.x,v.y,v.tx,v.ty,v.width,v.height))
            end
        end
        ctx.record('PHANTOMCHECK_SCREEN',('stage=%s viewer=%d shown=%d'):format(stage,p:get_id(),shown))
        GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('phantom_%s_p%d_%s'):format(ctx.run,p:get_id(),stage),1280,720)
    end)
    if frozen then wait(2);ctx.set_test_pause(false) end
end

function Check.start(ctx)
    return require('mifa_native_scenario').start(ctx,'PHANTOMCHECK',195,function(wait,await,check,owners)
        assert(ctx.expected_players==2 and ctx.expedition and ctx.pace_profile=='tuned' and ctx.expanded_spells)
        local c=ctx.combat
        owners('prepare',function()return #ctx.roster()==2 and ctx.training.phase()=='prepare' and ctx.round_view.inspect().visible end)
        wait(6)
        owners('start',function(id)return id~=1 or ctx.round_view.test_native_click('start') end)
        await(function()return ctx.training.phase()=='battle' end,80,'expedition did not start')
        local field=require('mifa_cardinal_check')
        local owner,origin,ox,oy,spawn,choose,level_up=field.field_targets_and_cards(ctx,wait,await,owners,'phantom')
        local peer=assert(c.hero(2))
        field.earn_trail_cards(level_up)
        for n=1,2 do
            level_up(21+n,function()return SPELL end)
            wait(2)
            owners('hud_'..n,function()
                return (ctx.growth_view.inspect().build_text or ''):find('前驱刃 '..n..'级',1,true)~=nil
            end)
            for _,a in ipairs({owner,peer}) do
                local s=c.spell_stats(a,SPELL)
                assert(s.spell_level==n and (s.ranks.AU_067 or 0)==0)
            end
        end
        ctx.seek_field_seal()
        field.break_active_seals(ctx,owner,await)
        choose('expansion_imprint','event',function(id)return id==1 and 'AU_067' or 'AU_007' end)
        wait(3)
        local left,right=c.spell_stats(owner,SPELL),c.spell_stats(peer,SPELL)
        check('imprint_per_owner',left.ranks.AU_067==1 and (right.ranks.AU_067 or 0)==0 and left.damage==right.damage
            and left.frequency==right.frequency and left.radius==right.radius and left.cast_range==right.cast_range,
            ('level=%d damage=%.3f frequency=%.5f radius=%.2f range=%.2f'):format(left.spell_level,left.damage,left.frequency,left.radius,left.cast_range))
        for _,a in ipairs(c.enemies()) do c.remove(a,'phantom_field_setup') end
        local targets,aim={},nil
        local function place(lane,depth,distance,angle)
            local rad=math.rad(angle)
            local a=spawn(ox+distance*math.cos(rad),oy+distance*math.sin(rad),'EN_001',8000)
            local p=a.unit:get_point()
            targets[#targets+1]={a=a,lane=lane,depth=depth}
            ctx.record('PHANTOMCHECK_TARGET',('target=%d lane=%d depth=%d x=%.3f y=%.3f hp=%.2f'):
                format(a.id,lane,depth,p:get_x(),p:get_y(),a.unit:get_hp()))
            return a
        end
        for lane,angle in ipairs({-24,0,24}) do
            for depth,distance in ipairs({288,460,640}) do
                local a=place(lane,depth,distance,angle)
                if lane==2 and depth==1 then aim=a end
            end
        end
        place(0,0,580,12)
        place(0,-1,82,180)
        local function position(source,other)
            other.unit:stop();other.unit:set_point(ctx.point(ox-80,oy-165),false)
            source.unit:stop();source.unit:set_point(origin,false)
            source.unit:set_facing(origin:get_angle_with(aim.unit:get_point()),0)
        end
        local function trial(source,other,marked)
            position(source,other)
            wait(5)
            if marked then capture(ctx,wait,'idle');wait(3) end
            local before={}
            for _,t in ipairs(targets) do before[t.a.id]=t.a.unit:get_hp() end
            local center=source.unit:get_point()
            local ahead=center:get_point_offset_vector(source.unit:get_facing(),100)
            ctx.record('PHANTOMCHECK_FACING',('source=%d x=%.3f y=%.3f tx=%.3f ty=%.3f native_angle=%.3f'):
                format(source.id,center:get_x(),center:get_y(),ahead:get_x(),ahead:get_y(),source.unit:get_facing()))
            local g=assert(c.cast_spell(source,SPELL))
            local last=-1
            await(function()
                if g.age~=last then
                    assert(g.age==last+1,'missing native fan step')
                    last=g.age
                    for i,b in ipairs(g.blades) do
                        ctx.record('PHANTOMCHECK_PATH',('id=%d blade=%d age=%d x=%.3f y=%.3f hits=%d state=%s'):
                            format(g.id,i,g.age,b.x,b.y,b.hits,b.ended or 'active'))
                    end
                    for _,t in ipairs(targets) do
                        ctx.record('PHANTOMCHECK_HP',('id=%d age=%d target=%d hp=%.3f'):format(g.id,g.age,t.a.id,t.a.unit:get_hp()))
                    end
                    if marked and (last==3 or last==6) then capture(ctx,wait,last==3 and 'fan' or 'piercing',g) end
                end
                return g.ended~=nil
            end,24,'fan did not finish')
            local count=marked and 2 or 1
            for _,t in ipairs(targets) do
                local expected=before[t.a.id]-(t.depth>0 and t.depth<=count and left.damage or 0)
                assert(math.abs(t.a.unit:get_hp()-expected)<.04,'wrong per-target native health')
            end
            for _,b in ipairs(g.blades) do assert(b.hits==count and b.ended=='target_cap') end
            check(marked and 'two_per_blade' or 'one_per_blade',not c.phantom.current(source),
                ('source=%d id=%d contacts=%d'):format(source.id,g.id,3*count))
            return g
        end
        trial(peer,owner,false)
        local done=trial(owner,peer,true)
        wait(5);capture(ctx,wait,'ended',done);wait(4)
        local cut=assert(c.cast_spell(owner,SPELL))
        wait(2)
        c.finish_round()
        check('round_cleanup',cut.ended=='round_ended' and #c.phantom.instances()==0 and #c.enemies()==0
            and not c.cast_spell(owner,SPELL),('id=%d age=%d'):format(cut.id,cut.age))
        owners('finished',function()
            for _,b in ipairs(cut.blades) do if ctx.phantom_view.inspect(b) then return false end end
            return true
        end)
    end)
end
return Check
