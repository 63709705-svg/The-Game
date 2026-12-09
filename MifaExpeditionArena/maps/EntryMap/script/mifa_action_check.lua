-- Run at the beginning of an open expedition battle, before other acceptance scenery.
local Check={}
function Check.run(ctx,wait,await,check)
    local c,e=ctx.combat,ctx.enemies
    local heroes,home,paths={}, {}, {}
    local lanes={0,145,-145,290}
    local function pos(a) return a.unit:get_point() end
    local function place(a,x,y)
        a.unit:stop()
        a.unit:set_point(ctx.point(x,y),false)
    end
    local function spawn(kind,candidates,hp,stationary)
        for _,p in ipairs(candidates) do
            local a=e.spawn(p[1],p[2],{kind=kind,fixture=true,hp=hp,stationary=stationary})
            if a then return a end
        end
        error('action_fixture_spawn_'..kind)
    end
    ctx.record('ACTION_CHECK_BEGIN','route=move_cast_native_release')
    e.set_ai(false);e.set_spawning(false);c.set_autocast(false)
    for i=1,4 do
        local a=c.hero(i)
        if c.alive(a) then
            heroes[#heroes+1]=a
            home[i]={p=pos(a),hp=a.unit:get_hp()}
            place(a,-380,lanes[i])
        end
    end
    local target=spawn('EN_001',{{640,0},{620,-180},{590,145}},600,true)
    for _,h in ipairs(heroes) do h.unit:move_to_pos(ctx.point(460,lanes[h.id])) end
    await(function()
        for _,h in ipairs(heroes) do if not h.unit:is_moving() then return false end end
        return true
    end,30,'all actual units began to walk')
    for _,h in ipairs(heroes) do paths[h.id]={x0=pos(h):get_x()} end
    wait(6)
    for _,h in ipairs(heroes) do
        local p=paths[h.id]
        p.x1=pos(h):get_x()
        local shot=assert(c.cast(h,target))
        p.key=shot.key
        check('hand_release_p'..h.id,shot.release_socket=='right_hand_effect' and shot.effect~=nil and h.unit:is_moving())
    end
    if arg.lua_mifa_capture=='yes' then y3.player.with_local(function(viewer)
        if viewer:get_id()==1 then GameAPI.screenshot_func_for_lua('MifaArenaCaptures','art_'..ctx.run..'_moving_cast',1280,720) end
    end) end
    wait(6)
    for _,h in ipairs(heroes) do
        local p=paths[h.id]
        local x2=pos(h):get_x()
        local before,after=p.x1-p.x0,x2-p.x1
        ctx.record('ACTION_TRACK',('actor=%d key=%s x0=%.3f x1=%.3f x2=%.3f frames=6 moving=%d')
            :format(h.id,p.key,p.x0,p.x1,x2,h.unit:is_moving() and 1 or 0))
        check('walk_speed_across_release_p'..h.id,before>20 and after>20 and after/before>.65 and after/before<1.45
            and h.unit:is_moving())
        h.unit:stop()
    end
    local lead=heroes[1]
    await(function() return not lead.unit:is_moving() end,20,'stop before stationary spell')
    local still=assert(c.cast(lead,target))
    check('stationary_hero_cast',still.release_socket=='right_hand_effect' and not lead.unit:is_moving())
    wait(12)
    c.remove(target,'action_fixture')
    for _,h in ipairs(heroes) do place(h,h.id==1 and 0 or -730,lanes[h.id]) end
    local crawler=spawn('EN_001',{{250,0},{220,50},{240,-60}},70,false)
    local spitter=spawn('EN_005',{{0,-380},{120,-450},{450,0}},70,false)
    e.set_ai(true)
    await(function() return crawler.applied_melee>0 and spitter.issued_ranged>0 end,155,'crawler bite and released spray')
    check('both_enemy_attacks',crawler.applied_melee>0 and spitter.issued_ranged>0)
    e.set_ai(false)
    local victim=heroes[#heroes]
    if #heroes>1 then
        victim.unit:kill_by(spitter.unit)
        await(function() return victim.death_recorded end,3,'hero death registered')
        local ok=c.revive(victim,home[victim.id].p)
        check('native_hero_death_and_revive',ok and c.alive(victim))
    end
    place(crawler,620,-130);place(spitter,650,180)
    crawler.unit:kill_by(lead.unit);spitter.unit:kill_by(lead.unit)
    await(function() return crawler.death_recorded and spitter.death_recorded end,5,'native enemy death registered')
    check('enemy_death_once',crawler.deaths==1 and spitter.deaths==1)
    for _,h in ipairs(heroes) do
        h.unit:stop();h.unit:set_point(home[h.id].p,false);h.unit:set_hp(home[h.id].hp)
    end
    e.set_ai(true);e.set_spawning(true);c.set_autocast(true)
    ctx.record('ACTION_CHECK_END',('seats=%d crawler=%d spitter=%d'):format(#heroes,crawler.id,spitter.id))
end
return Check
