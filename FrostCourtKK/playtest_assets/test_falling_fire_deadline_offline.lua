-- Drive spell impacts, enemy deaths, shard drops and all four reward queues on the same battle clock.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Expedition=require 'mifa_expedition'
local Progression=require 'mifa_progression'
local FireRite=require 'mifa_fire_rite'

local function scenario(prior_kills,first_inside)
    local f=fixture(true,6400)
    local w,c=f.world,f.c
    w.layout=require 'mifa_map_layout'
    local expedition=Expedition.new(w,c)
    w.expedition=expedition
    local growth=Progression.new(w,c,{pace='tuned',card_roll=function() return 0 end})
    w.choice_paused=growth.paused
    w.on_fire_rite_success=growth.on_event_success
    local rite=FireRite.new(w,c)
    w.on_enemy_death=function(actor,x,y)
        rite.on_enemy_death(actor,x,y)
        return growth.on_enemy_death(actor,x,y)
    end
    local heroes={}
    for seat=1,4 do heroes[seat]=f:hero(seat) end
    c.set_autocast(false)
    rite.start_round(expedition.population())
    local hero=heroes[1]
    assert(c.apply_upgrade(hero,'SP_008'))
    -- Earn the imprint through the event choice menu before starting the fire window.
    f.t=expedition.seal_deadline
    growth.on_seal_success{event='EV_002',round=f.r,tick=f.t}
    growth.activate_pending()
    for seat=1,4 do
        local s=growth.choice_state(seat)
        local id=seat==1 and 'AU_020' or s.choices[1].id
        assert(growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui'))
    end
    assert(hero.build.AU_020==1 and not growth.paused())

    local frozen=false
    local function freeze(on) frozen=on;c.set_paused(on) end
    local function pulse()
        if Arena.update_choice_pause(growth,frozen,false,freeze,function() return false end) then return end
        f.t=f.t+1
        rite.before_combat()
        c.step()
        rite.after_combat()
        growth.step(true)
        growth.activate_pending()
        freeze(growth.paused())
    end
    local function enemy(x,y,hp)
        local u=unit(x,y)
        function u:set_reward_exp(amount) assert(amount==0) end
        return c.register_enemy(u,'EN_001',hp)
    end
    f.t=7999
    pulse()
    local open=rite.state()
    assert(open.phase=='active' and open.total==8 and open.deadline==9200)
    local cx,cy=open.center.x,open.center.y
    hero.unit.p=point(cx,cy-800)
    for _=1,prior_kills do
        local target=enemy(cx,cy,1)
        assert(c.cast(hero,target))
        for _=1,50 do
            pulse()
            if target.death_recorded then break end
        end
        assert(target.death_recorded)
    end
    assert(rite.state().collected==prior_kills and growth.state().total==0)

    -- Put the two targets on opposite sides of the circle, outside one another's impact radius.
    -- Alternate the nearer enemy so success cannot depend on which death arrives first.
    local inside=enemy(cx-300,cy,100)
    local outside=enemy(cx+301,cy,100)
    hero.unit.p=point(cx+(first_inside and -250 or 250),cy-600)
    f.t=open.deadline-12
    local first=assert(c.cast_spell(hero,'SP_008'))
    local stars=first.group.stars
    assert(#stars==2 and stars[1].target==(first_inside and inside or outside))
    assert(stars[2].target==(first_inside and outside or inside))
    assert(math.abs(stars[1].damage-110.55)<1e-6 and math.abs(stars[2].damage-110.55)<1e-6)
    for _=1,11 do pulse() end
    assert(f.t==9199 and not inside.death_recorded and not outside.death_recorded)
    assert(rite.state().phase=='active' and rite.state().collected==prior_kills)
    local drops_before=#f:records('XP_ORB_DROP')
    pulse()
    assert(f.t==9200 and inside.death_recorded and outside.death_recorded)
    local died=f:records('UNIT_DIED')
    assert(tonumber(died[#died-1].target)==stars[1].target.id and tonumber(died[#died].target)==stars[2].target.id)
    assert(died[#died-1].tick==9200 and died[#died].tick==9200)
    assert(stars[1].hits==1 and stars[2].hits==1 and first.group.landed==2)
    local drops=f:records('XP_ORB_DROP')
    assert(#drops==drops_before+2 and inside.xp_orb_id~=outside.xp_orb_id)
    for _,row in ipairs({drops[#drops-1],drops[#drops]}) do
        assert(row.tick==9200 and row.amount=='4' and (row.id==inside.xp_orb_id or row.id==outside.xp_orb_id))
    end
    local completed=prior_kills+1==8
    local state=rite.state()
    assert(state.collected==prior_kills+1 and state.phase==(completed and 'success' or 'timeout'))
    local counted=f:records('FIRE_RITE_KILL')
    local ends=f:records('FIRE_RITE_END')
    assert(#counted==prior_kills+1 and counted[#counted].tick==9200 and tonumber(counted[#counted].target)==inside.id)
    assert(#ends==1 and ends[1].tick==9200 and ends[1].outcome==state.phase)
    -- Replay the two notifications in reverse order after the deadline decision.
    for i=2,1,-1 do
        local actor=stars[i].target
        w.on_enemy_death(actor,actor.death_x,actor.death_y)
    end
    rite.after_combat()
    growth.activate_pending()
    local rewards=f:records('FIRE_RITE_REWARD_QUEUED')
    assert(#rewards==(completed and 4 or 0) and #f:records('XP_ORB_DROP')==#drops)
    local ids={}
    for seat=1,4 do
        local s=growth.choice_state(seat)
        if completed then
            assert(s.event=='EV_004' and #growth.queue(seat)==1 and not ids[s.reward_id])
            ids[s.reward_id]=true
            pulse()
            assert(f.t==9200 and frozen)
            local id=s.choices[1].id
            assert(growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui'))
            local ok,why=growth.submit(seat,f.r,s.batch_id,s.reward_id,id,'ui')
            assert(ok and why=='already_submitted')
        else
            assert(not s.active and #growth.queue(seat)==0)
        end
    end
    assert(not growth.paused() and #f:records('CHOICE_APPLIED')==(completed and 8 or 4))
    for _=1,8 do pulse() end
    assert(f.t>9200 and c.falling.fx_count()==0 and rite.state().collected==state.collected)
    assert(#f:records('FIRE_RITE_REWARD_QUEUED')==#rewards and #f:records('FIRE_RITE_END')==1)
    print(('PASS tick 9200 first=%s: 2 distinct 110.55 stars, 2 kills and 2 shards; fire progress %d->%d, %s, %d personal rewards'):format(
        first_inside and 'inside' or 'outside',prior_kills,state.collected,state.phase,#rewards))
end

scenario(7,true)
scenario(7,false)
scenario(6,false)
