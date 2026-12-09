local fixture,unit,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local spell,multi,hunt='SP_008','AU_020','AU_021'
local function near(actual,expected)
    assert(math.abs(actual-expected)<.0001,('%.6f expected %.6f'):format(actual,expected))
end
local f=fixture(true,9000)
local c=f.c
c.set_autocast(false)
local growth=require('mifa_progression').new(f.world,c,{pace='tuned'})
local heroes,centers={}, {-6000,-2000,2000,6000}
for seat,x in ipairs(centers) do
    heroes[seat]=f:hero(seat,x,0)
    if seat>1 then assert(c.apply_upgrade(heroes[seat],spell)) end
end
local function offer(state,id)
    for _,card in ipairs(state.choices) do if card.id==id then return card end end
end
local function reward(event,picks)
    local fact={event=event,round=f.r,tick=f.t}
    if event=='EV_002' then growth.on_seal_success(fact) else growth.on_event_success(fact) end
    growth.activate_pending()
    for seat,id in ipairs(picks) do
        local state=growth.choice_state(seat)
        assert(state.kind=='event' and state.event==event)
        if seat==1 and event=='EV_002' then
            assert(not offer(state,multi) and not growth.submit(seat,f.r,state.batch_id,state.reward_id,multi,'ui'))
        end
        assert(offer(state,id))
        assert(growth.submit(seat,f.r,state.batch_id,state.reward_id,id,'ui'))
        local accepted,reason=growth.submit(seat,f.r,state.batch_id,state.reward_id,id,'ui')
        assert(accepted and reason=='already_submitted')
    end
end
reward('EV_002',{'AU_007',multi,hunt,hunt})
assert(c.apply_upgrade(heroes[1],spell))
reward('EV_001',{'AU_008','AU_007','AU_007',multi})
assert(#f:records('CHOICE_APPLIED')==8)

local expected={{201,0,0},{110.55,110.55,0},{0,0,271.35},{0,149.2425,149.2425}}
local casts,targets={},{}
for seat,x in ipairs(centers) do
    local low=f:enemy(x+200,0,3000)
    local far=f:enemy(x+1300,0,8000)
    local mid=f:enemy(x+600,0,8000)
    local outside=f:enemy(x-1300.01,0,14000)
    local immune=f:enemy(x+150,0,20000)
    immune.unit.flags['无敌']=true
    targets[seat]={low,mid,far,outside,immune}
    local cast=assert(c.cast_spell(heroes[seat],spell))
    casts[seat]=cast
    if seat==2 or seat==4 then
        local group=cast.group
        assert(group.count==2 and group.stars[1]==cast and group.stars[2].target==mid)
        assert(cast.target==(seat==2 and low or far))
        near(group.total_damage,seat==2 and 221.1 or 298.485)
    else
        assert(not cast.group and cast.target==(seat==1 and low or far))
    end
end
f:step(11)
assert(#f:records('DAMAGE_APPLIED',spell)==0)
f:step(1)
for seat,lane in ipairs(targets) do
    for i,hp in ipairs({3000,8000,8000,14000,20000}) do near(hp-lane[i].unit:get_hp(),expected[seat][i] or 0) end
    local group=casts[seat].group
    if group then assert(group.landed==2 and group.finished==2 and group.hits==2) end
    print(('MEASURE seat=%d stars=%d tick=%d near=%.4f middle=%.4f far=%.4f'):format(
        seat,group and group.count or 1,f.t,3000-lane[1].unit:get_hp(),8000-lane[2].unit:get_hp(),8000-lane[3].unit:get_hp()))
end
assert(#f:records('FALLING_GROUP_END',spell)==2)
f:step(6);assert(c.falling.fx_count()==0)

local function scene(rank)
    local room=fixture(true,9000)
    room.c.set_autocast(false)
    local hero=room:hero(1)
    assert(room.c.apply_upgrade(hero,spell))
    for i=1,rank do assert(room.c.apply_upgrade(hero,multi)) end
    return room,hero
end
-- Rank six emits seven independent hits even when there is a single valid target.
for _,available in ipairs({1,2,7}) do
    local room,hero=scene(6)
    assert(not room.c.preview_upgrade(hero,multi) and not room.c.apply_upgrade(hero,multi))
    assert(not room.c.cast_spell(hero,spell))
    local marks={}
    for i=1,available do
        local angle=2*math.pi*i/available
        marks[i]=room:enemy(850*math.cos(angle),850*math.sin(angle),10000)
    end
    local group=room.c.cast_spell(hero,spell).group
    local ranked=room.c.ranked_spell_enemies(hero,1300,false)
    local share=321.6/7
    assert(group.count==7 and #group.stars==7)
    local expected_hits={}
    for i,star in ipairs(group.stars) do
        local actor=ranked[(i-1)%available+1].actor
        assert(star.target==actor and star.ordinal==i)
        expected_hits[actor]=(expected_hits[actor] or 0)+1
        near(star.damage,share)
    end
    room:step(12)
    assert(group.finished==7 and group.landed==7 and group.hits==7)
    local ids,receipts={},room:records('DAMAGE_APPLIED',spell)
    assert(#receipts==7)
    for i,row in ipairs(receipts) do
        local star=group.stars[i]
        assert(row.key==star.key..'.t'..star.target.id and not ids[row.key])
        ids[row.key]=true
    end
    local sum=0
    for _,actor in ipairs(marks) do
        local loss=10000-actor.unit:get_hp()
        near(loss,expected_hits[actor]*share);sum=sum+loss
    end
    near(sum,321.6)
    print(('MEASURE rank=6 targets=%d stars=7 share=%.6f total=%.6f hits=%d'):format(available,share,sum,group.hits))
    room:step(6);assert(room.c.falling.fx_count()==0)
end

-- Ground, damage and order freeze at cast. Both overlapping circles hit each body once.
local room,hero=scene(1)
local low=room:enemy(350,0,3000)
local next_enemy=room:enemy(450,0,3000)
local volley=room.c.cast_spell(hero,spell).group
room:step(5)
low.unit.p=point(900,0)
local new=room:enemy(370,0,4000)
assert(room.c.apply_upgrade(hero,'UG_006') and room.c.apply_upgrade(hero,hunt))
room.c.set_paused(true);room:step(9)
assert(volley.stars[1].age==5 and volley.stars[2].age==5 and volley.finished==0)
room.c.set_paused(false);room:step(7)
assert(volley.landed==2 and volley.hits==4 and low.hits==0)
near(3000-next_enemy.unit:get_hp(),221.1);near(4000-new.unit:get_hp(),221.1)
assert(volley.stars[1].x==350 and volley.stars[1].target==low)
local next_cast=room.c.cast_spell(hero,spell)
assert(next_cast.target==new)
near(next_cast.group.total_damage,291.45*1.1)
local peer=room:hero(2,-4000,0)
assert(room.c.apply_upgrade(peer,spell) and room.c.apply_upgrade(peer,multi))
local peer_target=room:enemy(-4400,0,2000)
local active_peer=room.c.cast_spell(peer,spell).group
assert(room.c.leave_seat(1,'fixture_departure'))
assert(next_cast.group.finished==2 and next_cast.group.landed==0)
room:step(12);near(2000-peer_target.unit:get_hp(),221.1)
assert(active_peer.landed==2 and active_peer.hits==2)
room:step(6);assert(#room.c.falling.instances()==0 and room.c.falling.fx_count()==0)
print('PASS independent seats, real event rewards, replay, cap, stable targeting and cycling, ground snapshots, pause, overlapping hits and departure')

-- A fatal first share can synchronously end combat before later stars are processed.
local cut,source=scene(6)
local weak=cut:enemy(150,0,1)
local safe=cut:enemy(520,0,1800)
cut.world.on_enemy_death=function(actor) assert(actor==weak);cut.c.finish_round() end
local interrupted=cut.c.cast_spell(source,spell).group
cut:step(12)
assert(interrupted.finished==7 and interrupted.hits==1 and safe.hits==0)
assert(#cut:records('FALLING_GROUP_END',spell)==1 and #cut:records('FALLING_END',spell)==7)
assert(#cut.c.falling.instances()==0 and cut.c.falling.fx_count()==0)
print('PASS synchronous settlement records one hit, cancels all siblings and releases every effect')

-- Learning both starting spells must not let the borrowed spell crowd out the owner's starter card.
local mixed=fixture(true)
local menu=require('mifa_progression').new(mixed.world,mixed.c,{pace='tuned'})
for seat=1,4 do
    local lamp=seat%2==0
    local h=mixed.c.register_hero{id=seat,role_id=lamp and 'CH_002' or 'CH_001',
        player={is_alive=function() return true end},unit=unit(seat*400,0)}
    assert(mixed.c.apply_upgrade(h,lamp and 'SP_003' or 'SP_018'))
    assert(mixed.c.apply_upgrade(h,spell))
end
menu.on_event_success{event='EV_004',round=mixed.r,tick=mixed.t}
menu.activate_pending()
for seat=1,4 do
    local s=menu.choice_state(seat)
    local starter=seat%2==0 and 'AU_044' or 'AU_007'
    assert(#s.choices==3 and offer(s,multi) and offer(s,hunt) and offer(s,starter))
    assert(menu.submit(seat,mixed.r,s.batch_id,s.reward_id,starter,'ui'))
end
print('PASS both starter paths can choose their own imprint alongside Hunt and Multi-Star after cross-learning and receiving the fire reward')
