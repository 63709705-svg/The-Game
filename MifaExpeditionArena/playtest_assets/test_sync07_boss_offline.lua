-- Run from the project directory. Production MP_001 director/actors, event windows
-- moved to the boss boundary; only native units, navigation, input and UI are local.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Arena=require 'mifa_arena'
local Layout=require 'mifa_map_layout'
local function noop() end
local serial=0
arg.lua_mifa_legacy_enemy_models='yes'
y3.game.set_object_color=noop
y3.player.get_by_id=function(id) return {get_id=function() return id end} end
y3.sync={onSync=noop}
GameAPI={get_ui_resolution_y=function() return 900 end,get_random_int=function(low) return low end}
y3.unit={create_unit=function(_,_,p)
    local u=unit(p:get_x(),p:get_y())
    serial=serial+1
    u.id=serial
    function u:get_id() return self.id end
    function u:set_point(where) self.p=where end
    function u:replace_model(model) self.model=model end
    function u:get_model() return self.model end
    function u:add_state(state) self.flags[state]=true end
    function u:event(name,fn)
        if name=='单位-死亡' then self.native_death=fn end
        return {remove=noop}
    end
    for _,method in ipairs({'set_scale','set_name','set_blood_bar_type','set_name_show_type','set_alert_range',
        'set_reward_exp','play_animation','set_animation_speed','set_collision_radius'}) do u[method]=noop end
    return u
end}
local Widget={}
function Widget:create_child() return setmetatable({visible=true},{__index=Widget}) end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible() return self.visible end
function Widget:remove() self.visible=false end
for _,method in ipairs({'set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_text','set_intercepts_operations','set_widget_relative_scale','set_absolute_pos'}) do Widget[method]=noop end
y3.ui.get_ui=function() return Widget end
y3.ui.get_window_width=function() return 1600 end
y3.ui.get_window_height=function() return 900 end

local function run(success)
    local f=fixture(false,6400)
    local w,c=f.world,f.c
    w.layout,w.run=Layout,'sync07boss'
    local h=f:hero(1,0,0)
    function h.player:get_id() return 1 end
    local drawing_hud=false
    y3.player.with_local=function(fn) if drawing_hud then fn(h.player) end end
    c.set_autocast(false)
    local rows={}
    local original_record=w.record
    w.record=function(name,body)
        original_record(name,body)
        rows[name]=rows[name] or {}
        rows[name][#rows[name]+1]=f.events[#f.events]
    end
    local function count(name) return #(rows[name] or {}) end
    w.expedition=require('mifa_expedition').new(w,c)
    w.roster=function() return {1} end
    w.hero=function(seat) return seat==1 and h.unit end
    w.heroes,w.register_enemy,w.targetable,w.alive=c.heroes,c.register_enemy,c.targetable,c.alive
    local enemies=require('mifa_enemy').new(w)
    enemies.set_ai(false)
    w.spawn_seal_enemy=enemies.spawn
    local growth=require('mifa_progression').new(w,c,{pace='tuned'})
    w.choice_paused=growth.paused
    local seal=require('mifa_seal').new(w,c,true)
    local limit=w.expedition.limit
    assert(limit==9600)
    seal.test_window(limit-42,limit+40)
    local spores=require('mifa_nightspores').new(w,c,{start_tick=limit-42,deadline=success and limit or limit+40})
    local guide=require('mifa_seal_view').new(w)
    local boss=require('mifa_boss').new(w,c)
    local field={seal=seal,spores=spores,seal_view=guide,combat=c,growth=growth,enemies=enemies,record=w.record,
        feedback={clear=noop},road={clear=noop},element_view={reset=noop}}
    local won=false
    w.on_boss_defeated=function() won=true end
    local training=require('mifa_training').new{run=w.run,tick=w.tick,round=w.round,record=w.record,
        expedition=w.expedition,online=function(seat) return seat==1 end,paused=growth.paused,growth=growth.state,
        player=y3.player.get_by_id,prepare=noop,start=noop,lock_scene=noop,clean=noop,boss_defeated=function() return won end,
        pending_rewards=growth.has_pending_rewards,end_field=function()
            drawing_hud=true
            Arena.end_expedition_field(field)
            drawing_hud=false
        end,enter_boss=boss.start}
    training.initialize()
    assert(training.request(1,f.r,'start'))
    w.on_objective_death=seal.on_death
    w.on_enemy_death=function(...) return Arena.enemy_died(training,nil,growth,...) end
    local fact
    w.on_nightspores_success=function(event)
        fact=event
        assert(growth.on_event_success(event))
    end
    w.on_seal_success=function() error('unfinished seal awarded') end
    local function native_kill(a)
        a.unit:set_hp(0)
        a.unit.native_death(nil,{source_unit=h.unit})
        a.unit.native_death(nil,{source_unit=h.unit})
        assert(a.death_recorded)
    end
    local function place(x,y) h.unit.p=point(x,y) end
    local function shoot(a,distance,n)
        local p=a.unit:get_point()
        place(p:get_x()-distance,p:get_y())
        for _=1,n do assert(c.cast(h,a)) end
    end
    -- The production director fills its real late-game cap before either event opens.
    local peak=0
    local function measure_population()
        local n=#enemies.targets()
        peak=math.max(peak,n)
        assert(n<=enemies.cap(),('tick %d: %d live enemies exceed cap %d'):format(f.t,n,enemies.cap()))
    end
    for tick=9000,9556 do f.t=tick;enemies.step(tick);measure_population() end
    local cap=enemies.cap()
    assert(cap==32 and #enemies.targets()==cap,'director did not actually fill the field')
    local skips=0
    for _,r in ipairs(rows.EXPEDITION_SPAWN) do
        assert(tonumber(r.alive_before)<=tonumber(r.cap))
        if r.result=='cap' then assert(tonumber(r.alive_before)==cap);skips=skips+1 end
    end
    assert(skips>0,'no natural director slot was refused')
    -- One real ordinary death leaves an old XP shard. Let its vacancy refill naturally.
    native_kill(enemies.targets()[1])
    assert(count('XP_ORB_DROP')==1 and count('TRAINING_KILL')==1)
    local shard=growth.orbs()[1].id
    local marks,spore_fx={},{}
    local due,old_shot
    for tick=9557,limit do
        f.t=tick
        seal.before_combat();spores.before_combat();enemies.step(tick)
        measure_population()
        if tick==9558 then
            assert(seal.state().phase=='active' and spores.state().phase=='active')
            assert(#seal.state().targets==3 and #spores.state().targets==4)
            for i,m in ipairs(seal.state().targets) do marks[i]=m.actor end
            for i,m in ipairs(spores.state().targets) do spore_fx[i]=m.effect end
        elseif tick>=9559 and tick<=9561 then
            local m=assert(spores.state().targets[1])
            place(m.x,m.y)
        elseif tick==9568 or tick==9597 then
            assert(#enemies.targets()==cap)
            shoot(marks[tick==9568 and 1 or 2],60,3)
        elseif success and tick==due then
            -- A real lethal hit in the combat part of the retry beat opens one place.
            native_kill(enemies.targets()[1])
        elseif tick==limit then
            local target=enemies.targets()[1]
            shoot(target,700,1)
            local m=assert(spores.state().targets[1])
            place(m.x+(success and 0 or 180),m.y)
        end
        c.step()
        seal.after_combat();spores.after_combat()
        measure_population()
        if not due and count('SEAL_RELEASE_WAIT')==1 then due=tonumber(rows.SEAL_RELEASE_WAIT[1].tick)+20 end
        if tick==9598 then
            assert(seal.state().remaining==1 and spores.state().remaining==1)
            for _,r in ipairs(rows.SEAL_RELEASE_WAIT) do assert(r.reason=='cap') end
            assert(count('SEAL_RELEASE_WAIT')==2 and count('SEAL_RELEASE')==(success and 1 or 0))
            drawing_hud=true
            guide.update(seal.state())
            assert(guide.inspect().visible and guide.inspect().markers==1)
            drawing_hud=false
        end
    end
    assert(due and count('SPORE_PICKUP')==(success and 4 or 3))
    assert(spores.state().phase==(success and 'success' or 'active'))
    old_shot=assert(c.projectiles()[1],'old-field shot missing at handoff')
    assert(#enemies.targets()==cap and count('SEAL_BREAK')==2)
    local drops=#growth.orbs()
    assert(drops==(success and 2 or 1) and count('TRAINING_KILL')==drops)
    local staged=growth.has_pending_rewards()
    assert(staged==success and not growth.paused() and #growth.queue(1)==0)
    assert(not training.finish('win'))
    local entered=training.at_deadline()
    assert(entered==not success)
    assert(not guide.inspect().visible and guide.inspect().markers==0)
    assert(count('BOSS_FIELD_CLEARED')==1 and #enemies.targets()==0 and #growth.orbs()==0 and #c.projectiles()==0)
    local clear=rows.BOSS_FIELD_CLEARED[1]
    assert(tonumber(clear.orbs)==drops and tonumber(clear.projectiles)>=1 and clear.event=='active' and clear.seals=='1')
    for _,actor in ipairs(marks) do assert(not actor.unit:is_exist()) end
    for _,fx in ipairs(spore_fx) do assert(not fx.alive) end
    assert(count('SEAL_END')==1 and rows.SEAL_END[1].outcome=='boss' and count('SEAL_REWARD_QUEUED')==0)
    assert(count('SPORE_END')==1 and rows.SPORE_END[1].outcome==(success and 'success' or 'boss'))
    if success then
        assert(not boss.state().active and training.phase()=='battle' and not training.at_deadline())
        assert(not growth.on_event_success(fact))
        growth.activate_pending()
        local s=growth.choice_state(1)
        assert(s.active and s.batch_id=='r1.EV_001' and #s.choices>0 and not training.at_deadline())
        local function send() return growth.submit(1,f.r,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision) end
        assert(send())
        local ok,why=send()
        assert(ok and why=='already_submitted')
        assert(not growth.has_pending_rewards() and training.at_deadline())
    end
    assert(training.phase()=='boss' and boss.state().active and count('BOSS_SPAWN')==1)
    local leader=boss.state().actor
    assert(boss.start()==leader and not training.at_deadline())
    -- Deliver stale field callbacks after their normal retry time, with the boss still live.
    f.t=limit+40
    seal.before_combat();spores.before_combat();seal.on_death(marks[2]);seal.after_combat();spores.after_combat()
    enemies.step(f.t);c.step();growth.activate_pending()
    local picked,why=growth.try_pickup(shard,1)
    assert(not picked and why=='gone')
    assert(leader.unit:get_hp()==boss.state().max_hp and count('BOSS_SPAWN')==1 and old_shot.hit_actor==nil)
    assert(count('SEAL_OPEN')==1 and count('SPORE_OPEN')==1 and count('SEAL_END')==1 and count('SPORE_END')==1)
    assert(#enemies.targets()==0 and count('SEAL_RELEASE')==(success and 1 or 0))
    local awards=success and 1 or 0
    print(('SYNC07_FIELD peak_live=%d cap=%d live_after=%d seal_markers_after=%d orb_after=%d shots_after=%d'):format(
        peak,cap,#enemies.targets(),guide.inspect().markers,#growth.orbs(),#c.projectiles()))
    assert(count('SPORE_REWARD_QUEUED')==awards and count('CHOICE_APPLIED')==awards and count('XP_PICKUP')==0)
    assert(not training.finish('win'))
    native_kill(leader)
    assert(training.finish('win',leader.death_message_id) and not training.finish('win',leader.death_message_id))
    assert(count('BOSS_DEATH')==1 and count('TRAINING_LOCK')==1 and count('TRAINING_PAYLOAD')==1)
    assert(training.state(1).result.kills==drops and training.state(1).result.reason=='boss_defeated')
    print(('SYNC07_BOSS scenario=%s tick=%d cap=%d natural_cap_skips=%d seal_break=2 seal_wait=2 released=%d pending_before=%s published_before=0 spore_outcome=%s seal_outcome=boss old_mobs=%s old_shots=%s old_orbs=%d stale_pickup=%s reward_queue=%d choice=%d boss_spawn=1 boss_death=1 settlement=1')
        :format(success and 'last_pickup' or 'forced',limit,cap,skips,count('SEAL_RELEASE'),tostring(staged),
            rows.SPORE_END[1].outcome,clear.enemies,clear.projectiles,drops,why,awards,awards))
end
run(true)
run(false)
print('SYNC07_BOSS PASS')
