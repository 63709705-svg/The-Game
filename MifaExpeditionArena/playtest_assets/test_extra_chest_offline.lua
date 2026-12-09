-- Reuse the real OB_014, spitter and combat stack. Casting RL_016 is covered by the reward tests.
local field=assert(loadfile('playtest_assets/test_relic_chest_offline.lua'))('fixtures_only')
local function exercise(first_seat)
    local f,ai,chests,opened,place,tick=field()
    local function request(parent,seat,r)
        return chests.request_extra{round=r or f.r,chest_id=parent,seat=seat}
    end
    local function reject(expected,parent,seat,r)
        local ok,reason=request(parent,seat,r)
        assert(not ok and reason==expected,('expected %s; got %s'):format(expected,tostring(reason)))
    end
    f.t=1199;tick()
    local first=assert(chests.target())
    assert(first.source=='natural' and not first.parent_id)
    reject('not_opened',first.id,1)
    place(1,first.x,first.y);place(2,first.x,first.y);tick()
    assert(#opened==1 and opened[1].id==first.id and opened[1].source=='natural')
    for seat=1,4 do place(seat,-1500,seat*250) end
    place(1,0,0)
    f.t=3599;tick()
    local retained=assert(chests.target())
    assert(retained.id=='ob014_2' and retained.x==500 and retained.y==0)
    assert(request(first.id,first_seat))
    reject('duplicate_source',first.id,3-first_seat)
    reject('duplicate_source',first.id,first_seat)
    reject('wrong_round',first.id,first_seat,f.r-1)
    assert(chests.state().pending==1 and #chests.state().boxes==1)
    local contains=f.world.layout.contains
    f.world.layout.contains=function()return false end
    tick()
    assert(#f:records('CHEST_EXTRA_WAIT')==1 and #f:records('CHEST_SPAWN')==2)
    reject('duplicate_source',first.id,2)
    f.world.layout.contains=contains
    for _=1,19 do tick() end
    assert(chests.state().pending==1 and chests.target()==retained)
    tick()
    local state=chests.state()
    local extra=assert(state.boxes[2])
    assert(state.pending==0 and state.active==retained and #state.boxes==2 and retained.unit:is_exist() and retained.hp==16)
    assert(extra.id=='ob014_1_extra' and extra.source=='extra' and extra.parent_id==first.id)
    assert((retained.x-extra.x)^2+(retained.y-extra.y)^2>240^2 and extra.hp==16 and extra.x==0 and extra.y==500)
    assert(#f:records('CHEST_EXTRA_RESERVED')==1)
    reject('duplicate_source',first.id,2)

    -- Both boxes are on the locked shot line. The extra was created later but is nearer.
    local gap=math.sqrt((retained.x-extra.x)^2+(retained.y-extra.y)^2)
    local dx,dy=(retained.x-extra.x)/gap,(retained.y-extra.y)/gap
    place(1,extra.x+340*dx,extra.y+340*dy)
    local source=assert(ai.spawn(extra.x-180*dx,extra.y-180*dy,{kind='EN_005',fixture=true}))
    for _=1,65 do if extra.hp<16 then break end;tick() end
    assert(extra.hp==8 and extra.unit:get_hp()==8 and retained.hp==16)
    local hit=assert(f:records('CHEST_HIT')[1])
    assert(hit.id==extra.id and not chests.hit(retained,source,hit.shot,8,f.r))
    place(1,extra.x,extra.y+120);tick()
    assert(chests.target()==retained and #opened==2 and not extra.unit:is_exist())
    assert(opened[2].source=='extra' and opened[2].parent_id==first.id and opened[2].id==extra.id)
    reject('extra_source',extra.id,1)
    place(1,retained.x,retained.y);tick()
    assert(#opened==3 and opened[3].source=='natural' and not opened[3].parent_id)
    assert(request(retained.id,1))
    chests.clear('boss')
    assert(chests.state().pending==0 and #f:records('CHEST_EXTRA_CANCEL')==1)
    reject('field_closed',retained.id,1)
    f.t=5999;tick();assert(#chests.state().boxes==0)
    f.r=f.r+1
    for seat=1,4 do f.c.hero(seat).round=f.r end
    chests.reset('reset')
    reject('wrong_round',first.id,1,f.r-1)
    reject('not_opened',first.id,1)
    f.t=1199;tick()
    assert(chests.target().id=='ob014_1' and chests.target().source=='natural' and chests.state().pending==0)
    print(('PASS seats %d/%d: one reservation, one retry, natural retained, one extra at (%d,%d), actual projectile hit only extra; parent propagated, chains and old receipts rejected, pending cleared')
        :format(first_seat,3-first_seat,extra.x,extra.y))
end
exercise(1)
exercise(2)

local function close_with_two(reason)
    local f,_,chests,opened,place,tick=field()
    f.t=1199;tick()
    local original=assert(chests.target())
    place(1,original.x,original.y);tick()
    assert(#opened==1)
    assert(chests.request_extra{round=f.r,chest_id=original.id,seat=1})
    f.world.choice_paused=function()return true end
    tick()
    assert(#chests.state().boxes==0 and chests.state().pending==1)
    f.world.choice_paused=function()return false end
    tick()
    local extra=assert(chests.target())
    f.t=3599;tick()
    local natural=assert(chests.state().boxes[2])
    assert(chests.target()==extra and extra.source=='extra' and natural.source=='natural' and natural.id=='ob014_2')
    chests.clear(reason);chests.clear(reason)
    assert(not extra.unit:is_exist() and not natural.unit:is_exist() and #opened==1 and #chests.state().boxes==0)
    f.t=5999;tick()
    assert(#chests.state().boxes==0 and chests.state().pending==0)
    chests.reset('reset')
    assert(not chests.hit(extra,{id=31,kind='EN_005',team='enemy',round=f.r},'late',8,f.r))
    print('PASS '..reason..': pause withheld extra; later natural spawned beside existing extra, cleanup retired both exactly once, no late damage or awards')
end
close_with_two('boss')
close_with_two('round_ended')
