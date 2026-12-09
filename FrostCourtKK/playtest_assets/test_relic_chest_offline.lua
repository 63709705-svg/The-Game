local room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Chest=require 'mifa_relic_chest'
local function field()
    local f,heroes,ai,growth=room(true,{relic_pool={'RL_004','RL_005','RL_014'}})
    local w,c=f.world,f.c
    local create=y3.unit.create_unit
    y3.unit.create_unit=function(...)
        local u=create(...)
        function u:set_point(p) self.p=p end
        function u:set_scale(v) self.scale=v end
        return u
    end
    local awards={}
    w.on_chest_open=function(fact) awards[#awards+1]=fact;return true,'queued' end
    local chest=Chest.new(w,c)
    w.chest=chest
    ai.set_spawning(false)
    local function place(seat,x,y) heroes[seat].unit.p=w.point(x,y) end
    for id=1,4 do place(id,-1500,id*250) end
    place(1,0,0)
    local function tick(before)
        f.t=f.t+1;chest.before_combat()
        if before then before() end
        ai.step(f.t);c.step();chest.after_combat()
    end
    return f,ai,chest,awards,place,tick,growth
end
if ...=='fixtures_only' then return field end

local function race(kind,lethal)
    local f,ai,chest,awards,place,tick=field()
    f.t=1198;tick();assert(not chest.target())
    tick()
    local box=assert(chest.target())
    assert(box.x==500 and box.y==0 and box.id=='ob014_1' and box.hp==16 and box.unit:get_hp()==16)
    local x,y=box.x,box.y
    place(1,x+300,y)
    local source=assert(ai.spawn(x-300,y,{kind=kind,fixture=true}))
    assert(not chest.hit(box,source,'old',8,0))
    assert(not chest.hit(box,f.c.hero(1),'ally',8,f.r))
    local n=lethal and 2 or 1
    for _=1,190 do
        tick(function()
            local fire=f:records('SPIT_FIRE')[n]
            if fire and f.t==fire.tick+10 then
                place(3,x,y+120);place(2,x,y-120)
            end
        end)
        if chest.target() and box.hp==8 then
            local first=assert(f:records('CHEST_HIT')[1])
            assert(not chest.hit(box,source,first.shot,8,f.r) and box.hp==8)
        end
        if not chest.target() then break end
    end
    assert(not chest.target() and not box.unit:is_exist())
    local hits=f:records('CHEST_HIT')
    local closed=f:records('CHEST_END')
    assert(#hits==n and #closed==1 and closed[1].tick==hits[n].tick)
    assert(hits[1].kind==kind and hits[1].hp=='8' and hits[1].id==box.id)
    assert(#f:records('SPIT_FIRE')==n and #f:records('UNIT_DIED')==0)
    for _,ended in ipairs(f:records('SPIT_END')) do assert(ended.reason=='chest' and ended.hit=='0') end
    if lethal then
        assert(closed[1].outcome=='destroyed' and #awards==0 and hits[2].hp=='0')
    else
        assert(closed[1].outcome=='opened' and #awards==1 and awards[1].opener==2 and awards[1].id==box.id)
    end
    assert(not chest.hit(box,source,hits[1].shot,8,f.r))
    chest.after_combat()
    assert(#f:records('CHEST_END')==1)
    print(('%s: %d swept projectile hits, %s on tick %d; lowest contacting seat %d; awards %d')
        :format(kind,n,closed[1].outcome,closed[1].tick,tonumber(closed[1].opener),#awards))
end
race('EN_005',false)
race('EN_012',true)

local function intercept(obstacle)
    local f,ai,chest,awards,place,tick=field()
    f.t=1199;tick()
    local box=assert(chest.target())
    place(1,box.x+300,box.y)
    assert(ai.spawn(box.x-300,box.y,{kind='EN_005',fixture=true}))
    for _=1,60 do
        tick(function()
            local fired=f:records('SPIT_FIRE')[1]
            if fired and f.t==fired.tick+1 then
                if obstacle then
                    -- Rock radius 20 + projectile 12; its leading edge exactly matches the chest's.
                    f.world.layout.obstacles[#f.world.layout.obstacles+1]={x=box.x-40,y=box.y,radius=20}
                else
                    -- A party member enters the line after fire, outside interaction range.
                    place(2,box.x-160,box.y)
                end
            end
        end)
        if #f:records('SPIT_END')>0 then break end
    end
    local ended=assert(f:records('SPIT_END')[1])
    assert(ended.reason==(obstacle and 'rock' or 'hit') and chest.target()==box and box.hp==16)
    if not obstacle then assert(ended.hit=='2' and f.c.hero(2).unit:get_hp()==92) end
    assert(#f:records('CHEST_HIT')==0 and #awards==0)
    print('PASS first collision: '..(obstacle and 'rock wins tie with chest' or 'nearer moving hero absorbs shot before chest'))
end
intercept(true)
intercept(false)

local f,ai,chest,awards,place,tick=field()
local h=f.c.hero(1)
local blocked=f.world.layout.contains
f.world.layout.contains=function() return false end
f.t=1199;tick()
assert(not chest.target() and chest.state().next_tick==1220)
f.world.layout.contains=blocked
f.t=1219;tick()
local box=assert(chest.target())
assert(box.id=='ob014_1')
place(1,box.x,box.y+121)
chest.after_combat();assert(chest.target()==box)
assert(f.c.set_ghost(h,true))
place(1,box.x,box.y);chest.after_combat();assert(chest.target()==box)
chest.clear('boss');assert(not box.unit:is_exist() and not chest.target() and #awards==0)
f.r=f.r+1
for seat=1,4 do f.c.hero(seat).round=f.r end
chest.reset('reset')
f.t=1199;tick()
local next_box=assert(chest.target())
assert(next_box.id==box.id and next_box.round~=box.round)
assert(not chest.hit(box,{team='enemy',round=1,id=10},'old',8,1))
chest.clear('round_ended')
assert(not next_box.unit:is_exist() and #awards==0)
print('PASS no valid spawn, retry, 121cm outside, ghost excluded, boss/round cleanup, round-scoped IDs and stale hits')

local room2,_,boxes,_,move,tick2,growth=field()
room2.world.on_chest_open=growth.on_chest_open
room2.t=1199;tick2()
local first_box=boxes.target()
room2.t=3599;tick2()
assert(boxes.target()==first_box and boxes.state().next_tick==6000)
move(1,first_box.x,first_box.y);move(2,first_box.x,first_box.y);tick2()
growth.activate_pending()
for seat=1,4 do
    local s=growth.choice_state(seat)
    assert(s.kind=='relic' and s.chest_id==first_box.id and #s.choices>0)
    assert(growth.submit(seat,s.round,s.batch_id,s.reward_id,s.choices[1].id,'ui',s.revision))
end
local ok,reason=growth.on_chest_open{round=room2.r,tick=room2.t,id=first_box.id}
assert(not ok and reason=='duplicate_chest' and #room2:records('CHOICE_APPLIED')==4)
room2.t=5999;tick2()
assert(boxes.target().id=='ob014_2' and #room2:records('CHEST_SPAWN')==2)
print('PASS actual reward dispatcher: concurrent two-seat contact opened one chest, four eligible owners each claimed once, replay rejected; 3600 skipped occupied slot, second box at 6000')
