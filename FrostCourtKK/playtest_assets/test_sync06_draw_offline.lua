-- Production growth, account, choice UI and sync receiver; the SDK provides local UI, clock and seeded RNG here.
local fixture,unit=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local Account=require 'mifa_account'
local Session=require 'mifa_account_session'
local Growth=require 'mifa_progression'
local Choice=require 'mifa_choice_view'
local seed=assert(math.tointeger(os.getenv('MIFA_SYNC06_SEED') or 63017))
local modulus=2147483647
assert(seed>=1 and seed<modulus,'MIFA_SYNC06_SEED must be an integer between 1 and 2147483646')
local state,draws=nil,{}
y3.game.set_random_seed=function(value) assert(value==seed and not state);state=value end
y3.math={get_random_seed=function() return seed end}
y3.game.set_random_seed(seed)
GameAPI={get_random_int=function(low,high)
    assert(low==0 and (high==999 or high==5),'unexpected/native RNG range '..low..'/'..high)
    -- Park-Miller on Lua integers. Reject the incomplete tail when mapping to the inclusive SDK interval.
    local width=high-low+1
    local limit=(modulus-1)//width*width
    repeat state=state*48271%modulus until state-1<limit
    local value=low+(state-1)%width
    draws[#draws+1]={low=low,high=high,value=value}
    print(('RNG_TRACE seq=%d low=%d high=%d value=%d state=%d'):format(#draws,low,high,value,state))
    return value
end}
local f=fixture(false)
local c,w=f.c,f.world
w.run='sync06'
w.mode='manual'
c.set_autocast(false)
local heroes={f:hero(1),f:hero(2,-1600,0)}
for seat,h in ipairs(heroes) do
    h.player.get_id=function() return seat end
    h.player.handle=seat
end
local engine_record=w.record
w.record=function(name,body)
    engine_record(name,body)
    if f.r==1 and (name=='CHOICE_RNG' or name=='CHOICE_POOL') then print(name..' '..body) end
end

local backend=require('mifa_natural_party_check').room_accounts()
local profile='T'..('c'):rep(32)..'S06'
for _,h in ipairs(heroes) do
    assert(Account.seed_legacy(h.player,profile,{balance=550,rank=0,hunt_unlocked=false,paid={}},backend))
end
local phase='prepare'
local session=Session.new{profile_key=profile,backend=backend,roster=function() return {1,2} end,
    online=function(seat) return heroes[seat]~=nil end,player=function(id) return heroes[id].player end,
    hero=c.hero,stats=c.spell_stats,round=w.round,phase=function() return phase end,record=w.record}
session.prepare();session.step();session.step()
assert(session.ready())
for seat=1,2 do
    for _,study in ipairs({'RS_014','RS_018'}) do
        local rev=session.snapshot(seat).profile.revision
        assert(session.request(seat,f.r,Account.studies[study].action,'study.'..seat..'.'..study,rev))
        for _=1,7 do session.step() end
    end
    local p=session.snapshot(seat).profile
    assert(p.balance==0 and p.rerolls==1 and p.banishes==1)
end
phase='battle'
session.depart()
local g=Growth.new(w,c,{pace='tuned'})
w.on_enemy_death=g.on_enemy_death

-- Two local panels read a single authoritative offline simulation. Each button sends one real sync payload.
local viewer,widgets,receivers,views=1,{},{},{}
local Widget={}
local function noop() end
for _,name in ipairs({'set_z_order','set_anchor','set_ui_size','set_font_size','set_text_alignment','set_text_color',
    'set_intercepts_operations','set_widget_relative_scale','set_image'}) do Widget[name]=noop end
function Widget:create_child()
    local child=setmetatable({visible=true,handle=#widgets+1,x=0,y=0},{__index=Widget})
    widgets[child.handle]=child
    return child
end
function Widget:set_button_enable(v) self.enabled=v end
function Widget:set_visible(v) self.visible=v end
function Widget:is_visible() return self.visible end
function Widget:set_text(v) self.text=v end
function Widget:remove() self.visible=false end
function Widget:set_absolute_pos(x,y) self.x,self.y=x,y end
function Widget:get_absolute_x() return self.x end
function Widget:get_absolute_y() return self.y end
function Widget:add_local_event(event,callback) assert(event=='左键-点击');self.click=callback end
y3.ui={get_ui=function() return Widget end,get_window_width=function() return 1600 end,get_window_height=function() return 900 end}
y3.player.with_local=function(cb) return cb(heroes[viewer].player) end
GameAPI.get_ui_resolution_y=function() return 900 end
GameAPI.get_ui_comp_path=function(_,handle) return 'widget/'..handle end
GameAPI.get_comp_by_absolute_path=function(_,path) return tonumber(path:match('^widget/(%d+)$')) end
GameAPI.trigger_ui_touch_event_by_path=function(path,touch)
    local button=assert(widgets[GameAPI.get_comp_by_absolute_path(nil,path)])
    assert(touch==0 and button.visible and button.enabled)
    button.click(heroes[viewer].player)
end
local last_packet
y3.sync={onSync=function(channel,callback) assert(channel=='mifa_choice');receivers[viewer]=callback end,
    send=function(channel,data)
        assert(channel=='mifa_choice')
        last_packet=data
        receivers[viewer](data,heroes[viewer].player)
    end}
for seat=1,2 do
    viewer=seat
    views[seat]=Choice.new{test=true,snapshot=function(id) return g.choice_state(id) end,
        submit=function(...) return g.submit(...) end,reroll=function(...) return g.reroll(...) end,
        banish=function(...) return g.banish(...) end,pin=function(...) return g.pin(...) end,record=w.record}
end
local function screen(seat)
    viewer=seat
    views[seat].step()
    return views[seat].inspect()
end
local function click(seat,button)
    screen(seat)
    assert(views[seat].test_native_click(button),'missing UI control '..tostring(button))
end
local function signature(s)
    local cards={}
    for i,card in ipairs(s.choices) do cards[i]=('%s/%d'):format(card.id,card.tier or 0) end
    return table.concat(cards,',')
end
local function sample(stage,seat)
    local before=#draws
    local s=g.choice_state(seat)
    local panel=screen(seat)
    assert(s.active and not s.submitted and panel.visible and panel.revision==s.revision and #panel.buttons==#s.choices)
    local ids,tiers={},{}
    for i,card in ipairs(s.choices) do
        assert(panel.buttons[i].visible and panel.buttons[i].id==card.id)
        ids[i],tiers[i]=card.id,card.tier or 0
    end
    local pools=f:records('CHOICE_POOL')
    local offer
    for i=#pools,1,-1 do
        local e=pools[i]
        if e.reward==s.reward_id and tonumber(e.player)==seat and tonumber(e.applied_revision)==s.revision and e.status=='ready' then
            offer=e;break
        end
    end
    assert(offer and offer.options==table.concat(ids,',') and offer.tiers==table.concat(tiers,','),'exposed hand differs from the production pool receipt')
    assert(offer.arena_mode=='manual' and offer.pool_mode=='standard' and offer.pool_version=='MIFA-CHOICE-1' and tonumber(offer.seed)==seed)
    assert(#draws==before,'presentation drew RNG')
    print(('SYNC06_SAMPLE stage=%s seat=%d round=%d level=%d batch=%s reward=%s revision=%d rerolls=%d banishes=%d rng_seq=%d state=%d candidates=%s pool_phase=%s draw_before=%s draw_after=%s')
        :format(stage,seat,s.round,s.level,s.batch_id,s.reward_id,s.revision,s.rerolls,s.banishes,#draws,state,signature(s),offer.phase,offer.draw_before,offer.draw_after))
    return s
end
local function present(s,id)
    for _,card in ipairs(s.choices) do if card.id==id then return true end end
    return false
end
local function reopen(seat,stage)
    local s=sample(stage..'_before',seat)
    local before,offers=#draws,#f:records('CHOICE_POOL')
    views[seat].reset()
    assert(not views[seat].inspect().visible and g.choice_state(seat).active)
    local again=sample(stage..'_after',seat)
    assert(signature(s)==signature(again) and s.revision==again.revision and s.remaining_ticks==again.remaining_ticks)
    assert(s.rerolls==again.rerolls and s.banishes==again.banishes and #draws==before and #f:records('CHOICE_POOL')==offers)
end
local function resolve_batch()
    for _=1,12 do
        if not g.paused() then return end
        for seat=1,2 do
            local s=g.choice_state(seat)
            if s.active and not s.submitted and #s.choices>0 then click(seat,1) end
        end
        g.control_step()
    end
    assert(not g.paused(),'choice batch stayed open')
end
local function collect()
    local u=unit(55,0)
    local death
    function u:event(name,cb)
        if name=='单位-死亡' then death=cb end
        return {remove=noop}
    end
    local enemy=c.register_enemy(u,'EN_005',6)
    u:set_hp(0);death(nil,{source_unit=heroes[1].unit})
    local shard=assert(g.orbs()[1])
    assert(shard.id==enemy.xp_orb_id)
    f.t=f.t+1
    assert(g.try_pickup(shard.id,1))
    while #g.orbs()>0 do f.t=f.t+1;g.step(true) end
    c.remove(enemy,'sync06')
    g.activate_pending()
end
local function level(target)
    while g.state().level<target do
        if g.paused() then resolve_batch() end
        collect()
    end
    assert(g.paused() and g.choice_state(1).level==target)
end
level(2)
local tutorial=sample('tutorial',1)
assert(#draws==0 and tutorial.choices[1].id=='UG_006')
level(4)
local original=sample('ordinary',1)
local other=sample('ordinary',2)
assert(original.kind=='level' and original.choices[1].id:match('^UG_') and original.revision==1)
assert(#draws>=12 and original.rerolls==1 and original.banishes==1 and other.rerolls==1 and other.banishes==1)
reopen(1,'reopen_ordinary')
local selected=original.choices[1].id
local before=#draws
click(1,'banish')
assert(views[1].inspect().action_mode=='banish')
click(1,1)
local ban_packet=last_packet
local excluded=sample('banished',1)
assert(#draws==before and excluded.revision==original.revision+1 and excluded.banishes==0 and excluded.rerolls==1)
assert(#excluded.choices==2 and not present(excluded,selected) and g.is_banished(1,'level',selected))
assert(not g.is_banished(2,'level',selected) and signature(sample('other_after_banish',2))==signature(other))
local function reject(seat,payload,event,expected)
    local n=#draws
    viewer=seat
    receivers[seat](payload,heroes[seat].player)
    local logs=f:records(event)
    local e=assert(logs[#logs])
    assert(e.source==tostring(seat) and e.accepted=='0' and e.reason==expected,e.reason)
    assert(#draws==n)
end
reject(1,ban_packet,'CHOICE_CARD_ACTION_SYNC','stale_offer')
reject(2,ban_packet,'CHOICE_CARD_ACTION_SYNC','wrong_reward')
before=#draws
click(1,'reroll')
local redraw_packet=last_packet
local redrawn=sample('rerolled',1)
assert(#draws==before+6 and redrawn.revision==excluded.revision+1 and redrawn.rerolls==0 and redrawn.banishes==0)
assert(#redrawn.choices==3 and not present(redrawn,selected))
reject(1,redraw_packet,'CHOICE_REROLL_SYNC','stale_offer')
local exhausted={}
for k,v in pairs(redraw_packet) do exhausted[k]=v end
exhausted.revision=redrawn.revision
reject(1,exhausted,'CHOICE_REROLL_SYNC','insufficient')
reopen(1,'reopen_reroll')
local untouched=sample('other_after_reroll',2)
assert(signature(untouched)==signature(other) and untouched.revision==other.revision and untouched.rerolls==1 and untouched.banishes==1)
level(8)
local subsequent=sample('next_ordinary',1)
sample('next_ordinary',2)
assert(subsequent.choices[1].id:match('^UG_') and not present(subsequent,selected) and g.is_banished(1,'level',selected))
assert(subsequent.rerolls==0 and subsequent.banishes==0 and subsequent.reward_id~=redrawn.reward_id)
reopen(1,'reopen_next')
local receipt=f:records('CHOICE_RNG')
assert(#receipt==#draws,'choice trace count differs from the number of engine calls')
for i,e in ipairs(receipt) do
    local n=draws[i]
    assert(tonumber(e.seq)==i and tonumber(e.low)==n.low and tonumber(e.high)==n.high and tonumber(e.raw)==n.value)
    assert(tonumber(e.seed)==seed and e.pool_version=='MIFA-CHOICE-1')
end
-- A separate explicitly fixed one-card pool still uses the owner's purchased research.
-- Advancing the round restores its allowance by the normal prepare/depart route.
local function restart(options)
    g.finish_round()
    c.clear('reset')
    f.r,f.t=f.r+1,0
    for seat=1,2 do
        heroes[seat]=f:hero(seat,seat==1 and 0 or -1600,0)
        heroes[seat].player.get_id=function() return seat end
        heroes[seat].player.handle=seat
        viewer=seat;views[seat].reset()
    end
    phase='prepare'
    session.prepare();session.step();session.step()
    assert(session.ready())
    phase='battle';session.depart()
    g=Growth.new(w,c,options)
    w.on_enemy_death=g.on_enemy_death
end
restart{pace='tuned',general_options={'UG_006'}}
level(2)
local sole=g.choice_state(1)
assert(#sole.choices==1 and sole.rerolls==1)
before=#draws
local ok,why=g.reroll(1,sole.round,sole.batch_id,sole.reward_id,sole.revision)
local kept=g.choice_state(1)
local pools=f:records('CHOICE_POOL')
local attempt=assert(pools[#pools])
assert(not ok and why=='no_alternative' and #draws==before and attempt.status==why)
assert(attempt.phase=='reroll' and attempt.pool_mode=='custom' and attempt.draw_before==attempt.draw_after)
assert(tonumber(attempt.applied_revision)==sole.revision and kept.revision==sole.revision and kept.rerolls==sole.rerolls)
assert(signature(kept)==signature(sole))
print(('SYNC06_EDGE stage=fixed_single round=%d reward=%s candidate=%s result=%s draw_before=%s draw_after=%s revision=%d rerolls=%d')
    :format(kept.round,kept.reward_id,signature(kept),why,attempt.draw_before,attempt.draw_after,kept.revision,kept.rerolls))
-- A distinct boundary input. Real capped upgrades exhaust level 8's first three cards at tier 4.
-- A lower rarity would permit UG_005. A legal all-legendary sample can therefore revisit the same hand.
local rolls=0
restart{pace='tuned',card_roll=function(low,high)
    assert(low==0 and (high==999 or high==5))
    rolls=rolls+1
    return high==999 and 999 or 0
end}
for _,h in ipairs(heroes) do
    for _,id in ipairs({'UG_004','UG_009'}) do
        local stacks=0
        while c.apply_upgrade(h,id,4) do stacks=stacks+1;assert(stacks<=8) end
        assert(stacks>0)
    end
    assert(c.apply_upgrade(h,'UG_013',2))
end
level(8)
local repeated=g.choice_state(1)
assert(signature(repeated)=='UG_010/4,UG_011/4,UG_012/4' and c.preview_upgrade(heroes[1],'UG_005',1,8))
local prior=rolls
ok,why=g.reroll(1,repeated.round,repeated.batch_id,repeated.reward_id,repeated.revision)
kept=g.choice_state(1)
pools=f:records('CHOICE_POOL')
attempt=pools[#pools]
assert(not ok and why=='no_alternative' and rolls-prior==6 and #draws==before)
assert(attempt.status==why and attempt.rng_source=='injected' and attempt.seed=='unavailable')
assert(tonumber(attempt.draw_after)-tonumber(attempt.draw_before)==6 and tonumber(attempt.applied_revision)==repeated.revision)
assert(signature(kept)==signature(repeated) and kept.revision==repeated.revision and kept.rerolls==1)
print(('SYNC06_EDGE stage=same_random_hand round=%d reward=%s candidate=%s result=%s draw_before=%s draw_after=%s revision=%d rerolls=%d source=injected')
    :format(kept.round,kept.reward_id,signature(kept),why,attempt.draw_before,attempt.draw_after,kept.revision,kept.rerolls))
print(('SYNC06_DRAW PASS seed=%d rng_calls=%d state=%d banished=%s p1_allowance=0,0 p2_allowance=1,1'):format(seed,#draws,state,selected))
