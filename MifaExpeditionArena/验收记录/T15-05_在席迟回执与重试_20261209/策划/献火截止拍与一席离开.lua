-- Deaths go through production projectile, combat, event and reward code.
-- Each case keeps three teammates in the room when P2 leaves.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Layout=require 'mifa_map_layout'
local Rite=require 'mifa_fire_rite'
local Progression=require 'mifa_progression'
GameAPI={get_random_int=function(_,hi)return hi end}

local function run(stage,final_kill)
    local f=fixture(true,6400)
    local w,c=f.world,f.c
    w.layout=Layout
    w.expedition=require('mifa_expedition').new(w,c)
    local heroes={}
    for seat=1,4 do heroes[seat]=f:hero(seat,seat*150,0) end
    w.hero=function(id)return heroes[id].unit end
    c.set_autocast(false)
    local growth=Progression.new(w,c,{pace='tuned'})
    local rite=Rite.new(w,c)
    local fact
    w.choice_paused=growth.paused
    w.on_hero_left=growth.leave_seat
    w.on_enemy_death=function(a,x,y)
        rite.on_enemy_death(a,x,y)
        return growth.on_enemy_death(a,x,y)
    end
    w.on_fire_rite_success=function(s)
        assert(not fact)
        fact=s
        assert(growth.on_event_success(fact))
    end
    local function leave()
        assert(c.leave_seat(2,'native_disconnect'))
        assert(not c.leave_seat(2,'native_disconnect'))
        assert(rite.state().total==8)
    end
    rite.start_round(w.expedition.population())
    f.t=8000
    rite.before_combat()
    local center=assert(rite.state().center)
    local function hit(at,distance)
        f.t=at-1
        local body=unit(center.x+distance,center.y)
        function body:set_reward_exp(value)assert(value==0) end
        heroes[1].unit.p=point(center.x+distance+20,center.y)
        local victim=c.register_enemy(body,'EN_001',10)
        assert(c.cast(heroes[1],victim))
        f.t=at
        c.step()
        assert(victim.death_recorded)
        assert(not rite.on_enemy_death(victim,center.x+distance,center.y))
    end
    for tick=8001,8007 do hit(tick,100);rite.after_combat() end
    assert(rite.state().collected==7)
    hit(9200,final_kill and 300 or 301)
    if stage=='before_close' then leave() end
    rite.after_combat();rite.after_combat()
    if stage=='before_queue' then leave() end
    growth.activate_pending()
    local function submit(seat)
        local card=growth.choice_state(seat)
        assert(card.event=='EV_004' and card.batch_id=='r1.EV_004')
        local option=card.choices[1].id
        assert(growth.submit(seat,f.r,card.batch_id,card.reward_id,option,'ui',card.revision))
        local _,why=growth.submit(seat,f.r,card.batch_id,card.reward_id,option,'ui',card.revision)
        assert(why=='already_submitted')
    end
    if final_kill then
        if stage=='after_submit' then submit(2) end
        if stage=='after_queue' or stage=='after_submit' then
            local p2=growth.choice_state(2)
            leave()
            local _,why=growth.submit(2,f.r,p2.batch_id,p2.reward_id,'late','ui',p2.revision)
            assert(why=='offline')
        end
        for _,seat in ipairs({1,3,4}) do submit(seat) end
        assert(not growth.on_event_success(fact))
        growth.activate_pending()
    end
    local queued,applied={},{}
    for i=1,4 do queued[i]=0;applied[i]=0;assert(#growth.queue(i)==0) end
    for _,r in ipairs(f:records('FIRE_RITE_REWARD_QUEUED')) do
        local id=tonumber(r.player);queued[id]=queued[id]+1
    end
    for _,r in ipairs(f:records('CHOICE_APPLIED')) do local id=tonumber(r.player);applied[id]=applied[id]+1 end
    local q=table.concat(queued,',')
    local a=table.concat(applied,',')
    local expected_queue=not final_kill and '0,0,0,0' or
        ((stage=='after_queue' or stage=='after_submit') and '1,1,1,1' or '1,0,1,1')
    local expected_applied=not final_kill and '0,0,0,0' or (stage=='after_submit' and '1,1,1,1' or '1,0,1,1')
    assert(q==expected_queue and a==expected_applied,q..' '..a)
    local ends=f:records('FIRE_RITE_END')
    assert(#ends==1 and ends[1].outcome==(final_kill and 'success' or 'timeout'))
    assert(tonumber(ends[1].collected)==(final_kill and 8 or 7))
    assert(#f:records('XP_ORB_DROP')==8 and not growth.paused())
    print(('FIRE_LEFT stage=%s last_cm=%d tick=%d collected=%s/8 terminal=%s queued=%s applied=%s xp_orbs=8 paused=0')
        :format(stage,final_kill and 300 or 301,f.t,ends[1].collected,ends[1].outcome,q,a))
end
for _,stage in ipairs({'before_close','before_queue','after_queue','after_submit'}) do run(stage,true) end
run('before_close',false)
