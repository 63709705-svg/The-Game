-- Production boss movement, party unlock, defeat terminal and old-warning cleanup on MP_002.
local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local layout=require 'mifa_frost_layout'
local Pool=require 'mifa_boss_pool'
local function yes()return true end
local function noop()end
local wins={[1]=false,[2]=true}
local accounts={boss_unlocked=function(id)return wins[id] end}
assert(not Pool.party_unlocked(accounts,{1,2},yes));assert(Pool.draw(false,1,1)=='BS_001')
wins[1]=true;assert(Pool.party_unlocked(accounts,{1,2},yes));assert(Pool.draw(true,1,1)=='BS_002' and Pool.draw(true,2,1)=='BS_001')
local f=fixture(false);local w,c=f.world,f.c
w.layout,w.boss_kind,w.run=layout,'BS_002','local.brood'
local h=f:hero(1,-1910,-1700);h.player.get_id=function()return 1 end;c.set_autocast(false)
y3.sync={onSync=noop};y3.game.set_object_color=noop
function h.unit:get_id()return 1 end
function h.unit:get_key()return 200801 end
w.managed_round=true
y3.player.get_by_id=function(id)return {get_id=function()return id end}end
y3.unit={create_unit=function(_,_,p)
    local u=unit(p:get_x(),p:get_y())
    function u:get_id()return 1001 end
    function u:set_point(v)self.p=v end
    function u:replace_model(m)self.model=m end
    function u:get_model()return self.model end
    function u:add_state(k)self.flags[k]=true end
    function u:remove_state(k)self.flags[k]=nil end
    for _,k in ipairs({'set_scale','set_name','set_blood_bar_type','set_name_show_type','set_alert_range','set_reward_exp','play_animation','set_animation_speed','set_collision_radius','mover_line','move_to_pos','set_facing'})do u[k]=noop end
    return u
end}
local boss=require('mifa_boss').new(w,c)
local exp=require('mifa_expedition').new(w,c)
local training=require('mifa_training').new{run=w.run,tick=w.tick,round=w.round,record=w.record,
    expedition=exp,online=function(id)return id==1 end,paused=function()return false end,
    growth=function()return {level=1,xp=0,total=0}end,player=y3.player.get_by_id,prepare=noop,start=noop,
    lock_scene=noop,clean=function()boss.clear('round_ended')end,boss_defeated=function()return boss.state().defeated end,
    end_field=noop,enter_boss=boss.start}
training.initialize();assert(training.request(1,f.r,'start'));f.t=9600;assert(training.at_deadline())
local b=boss.state().actor
b.unit.p=point(1520,-1700)
local function step(t)f.t=t;boss.step()end
-- First geometrically eligible trial lies at -1050,-1700: the actual west stele. Every trial is also checked for pathability.
local candidates={}
h.unit.can_walk_to=function(_,origin,where)candidates[#candidates+1]={where:get_x(),where:get_y()};return false end
step(9620);local warn=f:records('BOSS_RETURN_WARN');assert(#warn==1 and tonumber(warn[1].due)==9644)
step(9643);assert(#f:records('BOSS_RETURN')==0)
step(9644);assert(#candidates>0 and #f:records('BOSS_RETURN')==0)
for _,xy in ipairs(candidates)do assert((xy[1]+1050)^2+(xy[2]+1700)^2>=(155+90+50)^2)end
h.unit.can_walk_to=yes
step(9645);step(9668);assert(#f:records('BOSS_RETURN')==0)
step(9669);local landed=b.unit:get_point();assert(#f:records('BOSS_RETURN')==1)
assert(layout.contains(landed:get_x(),landed:get_y(),90))
local hx,hy=h.unit:get_point():get_x(),h.unit:get_point():get_y()
assert(math.abs((landed:get_x()-hx)^2+(landed:get_y()-hy)^2-860^2)<.1)
for _,r in ipairs(layout.obstacles)do assert((landed:get_x()-r.x)^2+(landed:get_y()-r.y)^2>=(r.radius+90+50)^2)end
local srcx,srcy=landed:get_x(),landed:get_y()
b.unit.p=point(hx+400,hy)
for t=9670,9720 do step(t);if boss.state().attacks.pending_count>0 then break end end
assert(boss.state().attacks.pending_count==1)
local ghost=require('mifa_ghost').new(w,c)
w.on_hero_death=ghost.enter
w.on_defeat=function(key) assert(training.finish('loss',key)) end
assert(c.melee(b,h,2000,600) and h.death_recorded and ghost.unit(1))
assert(ghost.finish_if_down() and not ghost.finish_if_down() and not training.finish('loss','party.defeat'))
local rs=training.state(1).result
assert(rs and rs.outcome=='loss' and rs.reason=='all_down' and not boss.state().active and boss.state().attacks.pending_count==0)
assert(#f:records('TRAINING_PAYLOAD')==1)
for t=f.t+1,f.t+80 do step(t) end
assert(#f:records('BROOD_FIRE')==0)
print(('PASS locked mixed party, unlocked draw; obstructing west stele and %d unreachable trials excluded. First deadline 9644 no movement; retry 9669 lands (%.3f,%.3f), exactly 860cm from player.'):format(#candidates,srcx,srcy))
print('PASS valid BS_002 warning before party defeat; actual last death/ghost and one loss payload, all attacks cleared; zero delayed fires over 80 further ticks.')
