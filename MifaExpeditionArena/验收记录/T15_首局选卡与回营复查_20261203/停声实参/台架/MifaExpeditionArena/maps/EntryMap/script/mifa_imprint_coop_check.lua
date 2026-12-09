-- Four real network owners after the shared level and seal reward confirmations.
local Check={}

local function random_probe(ctx)
    local previous=y3.math.get_random_seed()
    local function sample(seed)
        y3.game.set_random_seed(seed)
        local values={}
        for index=1,12 do values[index]=GameAPI.get_random_int(0,65535) end
        return table.concat(values,',')
    end
    local a,b,c=sample(100606),sample(100606),sample(100607)
    y3.game.set_random_seed(previous)
    ctx.record('COOP4_RNG',('seed=100606 alternate=100607 first=%s repeat_values=%s other=%s restored=%d')
        :format(a,b,c,y3.math.get_random_seed()==previous and 1 or 0))
end

function Check.run(ctx,wait,await,check)
    local combat,growth,rescue,ghost=ctx.combat,ctx.growth,ctx.rescue,ctx.ghost
    assert(#ctx.roster()==4 and ctx.training.phase()=='battle' and not growth.paused())
    local heroes,original={},{}
    for id=1,4 do
        local h=assert(combat.hero(id))
        assert(combat.alive(h) and h.player:get_id()==id and h.unit:get_owner():get_id()==id)
        local p=h.unit:get_point()
        original[id]={x=p:get_x(),y=p:get_y()}
        heroes[id]=h
    end
    local function place(u,x,y)
        u:stop()
        u:set_point(ctx.point(x,y),false)
    end
    local function snapshot(phase)
        local bodies,builds,ghosts,controls={},{},{},{}
        for id,h in ipairs(heroes) do
            local r=combat.spell_stats(h).ranks
            bodies[id]=h.unit:get_id()
            controls[id]=ctx.hero(id):get_id()
            builds[id]=('%d.%d.%d.%d'):format(r.UG_006,r.UG_007,r.UG_008,r.AU_007)
            if ghost.unit(id) then ghosts[#ghosts+1]=id end
        end
        local s,g=ghost.state(),growth.state()
        local remaining=rescue.state().remaining
        ctx.record('COOP4_STATE',('phase=%s bodies=%s controls=%s builds=%s ghost_list=%s living=%d ghosts=%d left=%d level=%d xp=%d total=%d remaining=%d')
            :format(phase,table.concat(bodies,','),table.concat(controls,','),table.concat(builds,','),
                #ghosts>0 and table.concat(ghosts,',') or 'none',s.living,s.ghosts,s.left,g.level,g.xp,g.total,remaining))
        return table.concat(builds,','),g.total
    end
    local p1,p2,p3,p4=table.unpack(heroes)
    local builds,total=snapshot('before')
    check('coop4_four_owner_builds',builds=='1.0.0.1,0.1.0.1,0.0.1.1,1.0.0.1' and total==10
        and growth.state().level==2 and rescue.state().remaining==2 and ghost.state().living==4)
    random_probe(ctx)
    local enemy
    for _,p in ipairs({{760,0},{500,-380},{-440,190},{550,480}}) do
        enemy=ctx.enemies.spawn(p[1],p[2],{kind='EN_001',hp=200,fixture=true,stationary=true})
        if enemy then break end
    end
    assert(enemy,'missing four-seat combat target')
    place(enemy.unit,760,0)
    place(p1.unit,-640,480);place(p2.unit,-610,-440);place(p3.unit,-560,330);place(p4.unit,0,0)
    local enhanced=assert(combat.cast(p4,enemy))
    await(function() return enemy.hits==2 end,24,'P4 upgraded volley did not hit twice')
    check('coop4_upgraded_damage',enhanced.resolved and enhanced.hit_actor==enemy and enhanced.damage==11
        and math.abs(enemy.unit:get_hp()-178)<.02 and not enemy.death_recorded,
        ('source=4 target=%d burst=%d first=%s damage=%.2f actual=%.2f'):format(enemy.id,enhanced.burst,enhanced.key,enhanced.damage,enemy.unit:get_hp()))
    place(p3.unit,0,0);place(p4.unit,350,0)
    local hp=combat.spell_stats(p3).damage*.1
    p4.unit:set_hp(hp)
    local shot=assert(combat.cast(p3,enemy))
    await(function() return p4.death_recorded and ghost.unit(4) end,12,'native friendly fire did not enter ghost')
    local avatar=ghost.unit(4)
    check('coop4_one_friendly_death',shot.resolved and shot.hit_actor==p4 and shot.target==enemy and shot.relation=='ally'
        and not shot.can_proc and ctx.hero(4)==avatar and p4.deaths==1 and ghost.state().living==3,
        ('source=3 target=4 aim=%d burst=%d key=%s base=%.2f before=%.2f avatar=%d'):format(enemy.id,shot.burst,shot.key,shot.damage,hp,avatar:get_id()))
    place(avatar,0,360)
    await(function() return enemy.hits==3 end,22,'remaining orb did not pass the ghost')
    local waiting=rescue.state().targets[4]
    assert(waiting and waiting.progress==0)
    snapshot('ghost')
    place(p1.unit,130,360);place(p2.unit,-130,360)
    local start=ctx.tick()
    await(function() local t=rescue.state().targets[4]; return t and t.progress==25 end,32,'native rescue meter')
    local t=rescue.state().targets[4]
    local hud=ctx.rescue_view.inspect()
    local ring=hud.targets[4]
    check('coop4_two_rescuers_one_meter',ctx.tick()-start==25 and t.helpers==2 and t.progress==25 and t.unit==avatar
        and hud.quota_visible and hud.remaining==2 and ring and ring.radius==240 and math.abs(ring.ratio-25/60)<.015,
        ('target=4 progress=%d helpers=%d elapsed=%d ratio=%.3f quota=%d'):format(t.progress,t.helpers,ctx.tick()-start,ring and ring.ratio or -1,hud.remaining or -1))
    snapshot('channel')
    if arg.lua_mifa_capture=='yes' then y3.player.with_local(function(viewer)
        if viewer:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','imprint_'..ctx.run..'_rescue',1600,900) end
    end) end
    await(function() return p4.life==2 end,40,'native rescue failed')
    local after,after_total=snapshot('returned')
    local pos=p4.unit:get_point()
    local visible=ctx.rescue_view.inspect()
    check('coop4_rescue_return',ctx.tick()-start==60 and rescue.state().remaining==1 and combat.alive(p4)
        and ctx.hero(4)==p4.unit and not ghost.unit(4) and not avatar:is_exist() and p4.unit:has_state('无敌')
        and math.abs(p4.unit:get_hp()-50)<.01 and math.abs(pos:get_x())<2 and math.abs(pos:get_y()-360)<2
        and visible.remaining==1 and not visible.targets[4] and after==builds and after_total==total
        and not growth.paused() and not enemy.death_recorded and enemy.hits==3,
        ('target=4 life=%d hp=%.2f remaining=%d duration=%d unit=%d'):format(p4.life,p4.unit:get_hp(),rescue.state().remaining,ctx.tick()-start,p4.unit:get_id()))
    combat.remove(enemy,'coop4_done')
    await(function() return not p4.unit:has_state('无敌') end,22,'rescue shield did not end')
    for id,h in ipairs(heroes) do place(h.unit,original[id].x,original[id].y) end
    check('coop4_clean_handoff',#combat.enemies()==0 and #combat.projectiles()==0 and combat.pending_bursts()==0
        and #growth.orbs()==0 and growth.state().level==2 and growth.state().total==10)
end

return Check
