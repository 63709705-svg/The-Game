-- Exercise the native scenario's control flow with simulated units and local UI before reserving the real clients.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Progression=require 'mifa_progression'
local f=fixture(true)
local ctx,combat=f.world,f.c
local p1,p2=f:hero(1),f:hero(2)
ctx.expected_players,ctx.expedition,ctx.pace_profile,ctx.combat=2,{},'tuned',combat
local growth=Progression.new(ctx,combat,{pace='tuned'})
local owner,phase,cases=1,'prepare',{}
local function noop() end
local function movable(u)
    function u:set_point(p) self.p=p end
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
    local buttons={}
    for i,card in ipairs(growth.choice_state(owner).choices) do
        local icon=require('mifa_spell_icons')[card.id]
        buttons[i]={id=card.id,visible=true,image_visible=icon~=nil,image_id=icon}
    end
    return {buttons=buttons}
end,test_native_click=function(i)
    local state=growth.choice_state(owner)
    ctx.record('CHOICE_NATIVE_PROBE',('source=%d path=offline_fixture button=%d resolved=%d touch=0'):format(owner,i,i))
    return growth.submit(owner,ctx.round(),state.batch_id,state.reward_id,state.choices[i].id,'ui')
end}
ctx.growth_view={inspect=function()
    local b=combat.hero(owner).build
    local labels={}
    for _,id in ipairs(b.slots) do labels[#labels+1]=Build.name(id)..' '..Build.spell_level(b,id)..'级' end
    return {build_text=table.concat(labels,' ')}
end}
package.loaded.mifa_native_scenario={start=function(_,name,_,run)
    assert(name=='PIERCING')
    local function wait(count)
        for _=1,count do
            if not growth.paused() then f.t=f.t+1;combat.step() end
            growth.step()
        end
    end
    local function await(condition,limit,why)
        for _=1,limit do if condition() then return end;wait(1) end
        assert(condition(),why)
    end
    local function check(label,answer,detail)
        assert(answer,label);cases[#cases+1]=label
        ctx.record('PIERCING_CASE','name='..label..' pass=1 '..(detail or ''))
    end
    local function owners(label,action)
        for seat=1,2 do owner=seat;assert(action(seat),label..' '..seat) end
        check(label,true,'owners=2')
    end
    run(wait,await,check,owners)
    ctx.record('PIERCING_END',('cases=%d failures=0 owners=2'):format(#cases))
end}
require('mifa_piercing_check').start(ctx)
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
