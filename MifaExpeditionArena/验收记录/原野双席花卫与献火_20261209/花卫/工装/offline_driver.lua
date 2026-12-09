-- Runs the native test's Lua sequence against real director, AI, combat and progression, with mocked engine and GUI.
local _,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local layout=require 'mifa_map_layout'
local driver=require 'mifa_native_scenario'
local Arena=require 'mifa_arena'
local function noop()end
for n=1,2 do
    local f,h,ai,g=room(true)
    local world=f.world
    local active_id,in_driver=1,false
    local phase,selected='prepare',{}
    local handles={}
    local callbacks={}
    local original_start=driver.start
    local original_local=y3.player.with_local
    y3.player.with_local=function(fn)
        if in_driver then fn({get_id=function()return active_id end}) end
    end
    arg.lua_mifa_capture='no'
    local pts=world.layout.enemy_spawn_points
    for k in pairs(pts) do pts[k]=nil end
    for k,v in ipairs(layout.enemy_spawn_points) do pts[k]=v end
    for k,v in pairs(layout) do if k~='enemy_spawn_points' then world.layout[k]=v end end
    for i=n+1,4 do f.c.remove(h[i],'offline_seats') end
    local function configure(u)
        function u:set_point(p) self.p=p end
        u.set_scale=noop
        return u
    end
    for i=1,n do configure(h[i].unit) end
    local create=y3.unit.create_unit
    y3.unit.create_unit=function(...) return configure(create(...)) end
    world.chest=require('mifa_relic_chest').new(world,f.c)
    world.on_chest_open=g.on_chest_open
    local chosen=function(id)return selected[id]==true end
    local function click(action)
        if action=='CH_001' then selected[active_id]=true
        elseif action=='start' then phase='battle' end
        return true
    end
    local ctx={expected_players=n,run='offline',layout=layout,point=world.point,
        roster=function()return n==1 and {1} or {1,2} end,combat=f.c,enemies=ai,growth=g,
        chest=world.chest,tick=world.tick,round=world.round,role_selection={chosen=chosen},
        round_view={inspect=function()return {visible=phase=='prepare'} end,inspect_roles=function()return {visible=not chosen(active_id)} end,test_native_click=click},
        training={phase=function()return phase end,state=function()return {can_start=chosen(1) and (n==1 or chosen(2))} end},
        choice_view={test_native_click=function(slot)
            local view=g.choice_state(active_id)
            return g.submit(active_id,1,view.batch_id,view.reward_id,view.choices[slot].id,'local_test',view.revision)
        end}}
    ctx.record=function(kind,detail) world.record(kind,detail) end
    y3.timer=y3.timer or {}
    function y3.timer.loop(_,cb)
        handles[#handles+1]=cb
        local at=#handles
        return {remove=function()handles[at]=false end}
    end
    local scenario
    driver.start=function(_,_,_,fn)scenario=fn end
    local observe=flower_fixture.start(ctx)
    driver.start=original_start
    local orig=world.record
    world.record=function(kind,detail)
        orig(kind,detail);observe(kind,detail,f.r,f.t)
    end
    local function wait(k) for _=1,k do coroutine.yield() end end
    local function await(fn,limit,why)
        for _=1,limit do if fn() then return end;wait(1) end
        assert(fn(),why)
    end
    local function check(label,ok)assert(ok,label) end
    local function owners(label,fn)
        for k=1,n do active_id=k;await(function()return fn(k)==true end,160,label..k) end
        active_id=1
    end
    local thread=coroutine.create(function() scenario(wait,await,check,owners) end)
    local frozen=false
    local function change(v)if frozen~=v then f.c.set_paused(v);ai.set_paused(v);frozen=v end end
    for frame=1,8500 do
        if phase=='battle' and not Arena.update_choice_pause(g,frozen,false,change,function()return false end) then
            f.t=f.t+1
            world.chest.before_combat();ai.step(f.t);f.c.step();world.chest.after_combat();g.step(true);g.activate_pending();change(g.paused())
        end
        for _,fn in ipairs(handles)do if fn then fn() end end
        in_driver=true
        local ok,why=coroutine.resume(thread)
        in_driver=false
        assert(ok,('frame=%d battle=%d %s'):format(frame,f.t,tostring(why)))
        if coroutine.status(thread)=='dead' then break end
    end
    y3.player.with_local=original_local
    assert(coroutine.status(thread)=='dead','did not finish')
    print(('PASS offline rehearsal of native sequence for %d seat(s) completed at battle tick %d with real detector, combat, chest and account-independent rewards'):format(n,f.t))
end
