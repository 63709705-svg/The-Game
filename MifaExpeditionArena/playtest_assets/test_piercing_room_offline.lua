-- Exercise the native scenario's control flow with simulated units and local UI before reserving the real clients.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local suite=... or 'piercing'
assert(suite=='piercing' or suite=='lampfield' or suite=='stepmark' or suite=='beam' or suite=='seeking' or suite=='forkbeam' or suite=='beamaura')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
local f=fixture(true)
local ctx,combat=f.world,f.c
local p1,p2=f:hero(1),f:hero(2)
ctx.expected_players,ctx.expedition,ctx.pace_profile,ctx.combat=2,{},'tuned',combat
local range_combat=require('mifa_spell_range_fixture').reward_combat(combat,ctx.record)
local growth=Progression.new(ctx,range_combat,{pace='tuned',general_options=Build.order})
local owner,phase,cases=1,'prepare',{}
local function noop() end
local moving_units={}
local function movable(u)
    moving_units[#moving_units+1]=u
    function u:set_point(p) self.p=p end
    function u:move_to_pos(p) self.destination=p end
    function u:stop() self.destination=nil end
    return u
end
movable(p1.unit);movable(p2.unit)
ctx.growth=growth
ctx.roster=function()return {1,2} end
ctx.training={phase=function()return phase end}
ctx.record('READY','players=2 roster=1,2 session=offline_simulation')
ctx.round_view={inspect=function()return {visible=phase=='prepare'} end,
    test_native_click=function()phase='battle';return true end}
ctx.enemies={set_ai=noop,set_spawning=noop,spawn=function(x,y,options)
    local u=movable(unit(x,y))
    if suite=='seeking' then
        function u:set_attr(key,value)self.attributes=self.attributes or {};self.attributes[key]=value end
        function u:get_attr(key)return self.attributes and self.attributes[key] or 100 end
    end
    u.set_reward_exp=noop
    function u:event(name,fn)
        if name=='单位-死亡' then self.died=fn end
        return {remove=noop}
    end
    function u:kill_by(source) self.hp=0;self.died(nil,{source_unit=source}) end
    return combat.register_enemy(u,options.kind,options.hp)
end}
ctx.on_enemy_death=function(actor,x,y)
    growth.on_enemy_death(actor,x,y)
end
ctx.choice_view={inspect=function()
    local state,buttons=growth.choice_state(owner),{}
    for i,card in ipairs(state.choices) do
        local icon=require('mifa_spell_icons')[card.category=='spell_upgrade' and card.spell_id or card.id]
        buttons[i]={id=card.id,visible=true,image_visible=icon~=nil,image_id=icon}
    end
    return {buttons=buttons,visible=state.active,visible_button_count=#buttons,spell_id=state.spell_id,reward_id=state.reward_id}
end,test_native_click=function(i)
    local state=growth.choice_state(owner)
    ctx.record('CHOICE_NATIVE_PROBE',('source=%d path=offline_fixture button=%d resolved=%d touch=0'):format(owner,i,i))
    return growth.submit(owner,ctx.round(),state.batch_id,state.reward_id,state.choices[i].id,'ui')
end}
y3.player.with_local=function(action)
    local previous=owner
    owner=1
    action({get_id=function() return 1 end})
    owner=previous
end
ctx.growth_view={inspect=function()
    local b=combat.hero(owner).build
    local labels={}
    for _,id in ipairs(b.slots) do labels[#labels+1]=Build.name(id)..' '..Build.spell_level(b,id)..'级' end
    return {build_text=table.concat(labels,' ')}
end}
if suite=='stepmark' or suite=='seeking' or suite=='forkbeam' or suite=='beamaura' then
    -- The real twin-client room destroys the native models. This dry run starts at the seal reward callback.
    ctx[suite=='stepmark' and 'seek_stepmark_seal' or 'seek_beam_seal']=function() f.t=2999 end
    require('mifa_cardinal_check').break_active_seals=function()
        f.t=3000
        growth.on_seal_success({event='EV_002',round=f.r,tick=f.t})
        growth.activate_pending()
    end
end
package.loaded.mifa_native_scenario={start=function(_,name,_,run)
    assert(name==(suite=='beam' and 'BEAMCHECK' or suite:upper()))
    local function wait(count)
        for _=1,count do
            -- These checks run in P1's VM. The remote owner sends its own personal
            -- follow-up via the same simulated button handler while P1 waits for sync.
            local peer=growth.choice_state(2)
            if peer.kind=='spell_upgrade' and not peer.submitted then
                for i,card in ipairs(peer.choices) do
                    if card.stat=='frequency' then
                        local previous=owner
                        owner=2;assert(ctx.choice_view.test_native_click(i));owner=previous
                        break
                    end
                end
            end
            if suite~='piercing' then combat.set_paused(growth.paused()) end
            if not growth.paused() then
                for _,moving in ipairs(moving_units) do
                    if moving.destination then
                        local d=moving.destination
                        local px,py=moving.p:get_x(),moving.p:get_y()
                        local dx,dy=d:get_x()-px,d:get_y()-py
                        local ratio=math.min(1,10/math.max(1,math.sqrt(dx*dx+dy*dy)))
                        moving:set_point(point(px+dx*ratio,py+dy*ratio))
                    end
                end
                f.t=f.t+1
                combat.step()
            end
            growth.step()
        end
    end
    local function await(condition,limit,why)
        for _=1,limit do if condition() then return end;wait(1) end
        assert(condition(),why)
    end
    local function check(label,answer,detail)
        assert(answer,label);cases[#cases+1]=label
        ctx.record(name..'_CASE','name='..label..' pass=1 '..(detail or ''))
    end
    local function owners(label,action)
        for seat=1,2 do owner=seat;assert(action(seat),label..' '..seat) end
        check(label,true,'owners=2')
    end
    run(wait,await,check,owners)
    ctx.record(name..'_END',('cases=%d failures=0 owners=2'):format(#cases))
end}
local driver=require('mifa_'..suite..'_check')
driver.start(ctx)
if suite=='beamaura' then
    print(('PASS beam aura paired room: %d cases, %d aura pulses, %d beam damage receipts. Seal callback simulated.'):format(#cases,#f:records('AURA_PULSE'),#f:records('DAMAGE_APPLIED','SP_001')))
    return
end
if suite=='forkbeam' then
    print(('PASS forked beam normal reward and two-seat comparison: %d cases, %d locks, %d pulse damage receipts. Seal callback simulated.'):format(#cases,#f:records('BEAM_LOCK','SP_001'),#f:records('DAMAGE_APPLIED','SP_001')))
    return
end
if suite=='seeking' then
    print(('PASS SP_001/AU_003 paired normal reward, held lock, live boundary and per-owner damage: %d cases, %d lock and %d damage receipts. Seal reward callback simulated.'):format(#cases,#f:records('BEAM_LOCK','SP_001'),#f:records('DAMAGE_APPLIED','SP_001')))
    return
end
if suite=='beam' then
    print(('PASS SP_001 simulated short room: %d cases, %d ordered locking events, %d pulse and %d damage receipts.'):format(#cases,#f:records('BEAM_LOCK','SP_001'),#f:records('BEAM_PULSE','SP_001'),#f:records('DAMAGE_APPLIED','SP_001')))
    return
end
if suite=='stepmark' then
    local casts=f:records('AREA_CAST','SP_005')
    local pulses=f:records('AREA_PULSE','SP_005')
    local hits=f:records('DAMAGE_APPLIED','SP_005')
    assert(#casts==4 and #pulses==3 and #hits==5)
    print(('PASS simulated two-seat Step Mark progression and contact: %d cases, four marks, three blasts, five enemy HP receipts. Seal reward entry is simulated here.'):format(#cases))
    return
end
if suite=='lampfield' then
    assert(#f:records('AREA_CAST','SP_018')==4 and #f:records('DAMAGE_APPLIED','SP_018')==4)
    print(('PASS simulated SP_018 two-seat room: %d cases, four pulses, four scored enemy hits.'):format(#cases))
    return
end
assert(#cases==13 and #f:records('DAMAGE_APPLIED','SP_011')==6)
local writes=0
y3.save_data={load_table=function()writes=writes+1;return {} end}
local native_player={get_id=function()return 1 end,upload_save_data=function()writes=writes+1 end}
local payload={match_id='sim.r1',player_id=1,outcome='loss',reason='all_down',ticks=10,kills=0,personal_kills=0,
    level=1,xp=0,total_xp=0,reward=0}
local stored,reason=require('mifa_training_save').submit(native_player,payload,require('mifa_piercing_check').save_backend)
assert(not stored and reason=='read_failed' and writes==0)
combat.clear('reset')
print('PASS full two-seat scenario control flow on simulated SDK: six level choices per seat, separate HUDs, 13 cases, 2 missiles, 6 ordered damage receipts. Native rendering, buttons, timing and network require Y3.')
