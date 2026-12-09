-- Use the native shot simulation with fixture bodies, including the real damage tickets.
local _,_,point=assert(loadfile('playtest_assets/test_piercing_missile_offline.lua'))('fixtures_only')
local make_room=assert(loadfile('playtest_assets/test_flower_sentry_offline.lua'))('fixtures_only')
local Spitter=require 'mifa_spitter'

local function scenario(options)
    local f,heroes,ai=make_room(false)
    local shots=Spitter.new(f.world)
    ai.set_spawning(false)
    local y=-1000
    local span=options.span or 264
    local offset=options.offset or 0
    local function settle(tick)
        while f.t<tick do
            f.t=f.t+1
            shots.step(f.t)
            f.c.step()
        end
    end
    local function aim(kind,x,sy,seat,tx,ty)
        local source=assert(ai.spawn(x,sy,{kind=kind,fixture=true}))
        local hero=heroes[seat]
        ty=ty or sy
        hero.unit.p=point(tx,ty)
        shots.think({actor=source},f.t,hero,math.sqrt((tx-x)^2+(ty-sy)^2))
        return ('r1.v%d.1'):format(source.id)
    end
    f.t=1
    local acid=aim('EN_005',0,y,1,690)
    local flower
    if options.cross_delay then
        settle(1+options.cross_delay)
        flower=aim('EN_012',240,y-240,2,240,y+450)
    else
        flower=aim(options.second or 'EN_012',span,y+offset,2,span-690)
    end
    local third
    if options.third then third=aim('EN_005',0,y,3,690) end
    settle(21+(options.cross_delay or 0))
    assert(#f:records('SPIT_FIRE')==(third and 3 or 2))
    for seat,hero in ipairs(heroes) do hero.unit.p=point(1900,seat*300) end
    if options.rock then
        f.world.layout.obstacles={{x=options.rock[1],y=y+options.rock[2],radius=1}}
    end
    settle(77+(options.cross_delay or 0))
    local ended={}
    for _,event in ipairs(f:records('SPIT_END')) do
        assert(not ended[event.key],'shot finished twice')
        ended[event.key]=event
    end
    local warnings,flying=shots.counts()
    assert(warnings==0 and flying==0 and #f:records('DAMAGE_APPLIED')==0)
    if third then assert(ended[third].reason=='timeout') end
    return assert(ended[acid]),assert(ended[flower])
end

local function clash(a,b,tick)
    assert(a.reason=='clash' and b.reason=='clash')
    assert(a.tick==tick and b.tick==tick and a.detail==b.key and b.detail==a.key)
end

-- Both sampled endpoints lie outside the combined radius. Contact occurs between them.
local a,b=scenario({offset=23.5})
clash(a,b,27)
assert(math.abs(tonumber(a.x)-(264-math.sqrt(24^2-23.5^2))/2)<0.01)
a,b=scenario({offset=24})
clash(a,b,27)
a,b=scenario({offset=24.25})
assert(a.reason=='timeout' and b.reason=='timeout')
print('PASS swept grazing contact, exact 24 cm tangency and 24.25 cm near miss')

-- Both rays pass through (240,-1000). A two-tick stagger keeps their centres
-- over 33 cm apart at closest approach, so both reach their own expiry tick.
a,b=scenario({cross_delay=0})
clash(a,b,31)
a,b=scenario({cross_delay=2})
assert(a.reason=='timeout' and a.tick==77 and b.reason=='timeout' and b.tick==79)
print('PASS perpendicular rays with a shared crossing point, simultaneous vs two ticks apart')

-- An earlier rock intercept suppresses the clash. Move the rock off axis
-- and the two shots meet before either reaches the solid.
a,b=scenario({span=240,rock={117.5,0}})
assert(a.reason=='rock' and b.reason=='rock' and a.tick==26 and b.tick==26)
a,b=scenario({span=240,rock={120,12}})
clash(a,b,26)
print('PASS terrain before and after the candidate clash in the same tick')

a,b=scenario({third=true})
clash(a,b,26)
a,b=scenario({second='EN_005'})
assert(a.reason=='timeout' and b.reason=='timeout')
print('PASS simultaneous contenders consume one pair only, and same-kind shots pass through')
