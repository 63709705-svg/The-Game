-- Exercise the released reward, spell snapshot, elemental status and round cleanup paths.
local room,point=assert(loadfile('playtest_assets/test_companion_armor_offline.lua'))('fixtures_only')
local Build=require 'mifa_spell_build'
local Relics=require 'mifa_relics'
local ITEM,SCROLL='RL_001','RL_016'

local function near(a,b,label)
    assert(math.abs(a-b)<.000002,('%s: got %.9f, expected %.9f'):format(label,a,b))
end
local function preview(hero,seats,pct)
    local card=assert(Relics.preview(hero.build,ITEM,seats))
    assert(card.display_value==('每槽+10%% 共+%d%%'):format(pct),card.display_value)
end

for _,size in ipairs({1,2}) do
    for _,source in ipairs({'natural','scroll_bonus','extra'}) do
        local f,c,h,g,natural,extra,pick=room(size)
        local first=source=='natural' and ITEM or SCROLL
        local choices={[size]=first}
        if size==2 then choices[1]='RL_014' end
        preview(h[size],size,0)
        natural('parent',choices)
        if source=='scroll_bonus' then f:choose_bonus(size,ITEM) else f.roll='low' end
        for seat=1,size do pick(seat,choices[seat]) end
        if source=='extra' then
            assert(not g.has_relic(size,ITEM))
            extra('parent',size,ITEM)
            for seat=1,size do
                if seat==size then pick(seat,ITEM) else pick(seat,nil,ITEM) end
            end
        end
        local grants=0
        for _,row in ipairs(f:records('RELIC_ACQUIRED')) do
            if row.option==ITEM then
                grants=grants+1
                assert(row.player==tostring(size) and row.origin==(source=='scroll_bonus' and source or 'choice'))
            end
        end
        assert(grants==1 and g.has_relic(size,ITEM) and not g.paused())
        assert(size==1 or not g.has_relic(1,ITEM))
        assert(c.spell_stats(h[size],'SP_003').element_damage_bonus_pct==0)
    end
end
print('PASS three supply paths separately grant the owner RL_001 in solo and two-seat games; zero completed slots give zero bonus')

local f,c,h,g,natural,extra,pick=room(2)
local owner,peer=h[1],h[2]
local orb,other='SP_003','SP_007'
local function to_level(hero,spell,level)
    while Build.spell_level(hero.build,spell)<level do assert(c.apply_upgrade(hero,spell)) end
end
local function expect_slots(hero,count,bonus)
    local stats=c.spell_stats(hero,orb)
    assert(stats.attunement_count==count and stats.element_damage_bonus_pct==bonus)
end
local function target(x,y)
    local foe=f:enemy(x,y,10000)
    function foe.unit:get_collision_radius()return 10 end
    function foe.unit:set_point(p)self.p=p end
    return foe
end
local function shoot(hero,x,y)
    local foe=target(x,y)
    local shot=assert(c.cast_spell(hero,orb,foe))
    return foe,shot
end
local function contact(foe,raw)
    local before=foe.unit:get_hp()
    for _=1,20 do
        f:step(1)
        if foe.unit:get_hp()<before then break end
    end
    near(before-foe.unit:get_hp(),raw,'direct spell HP loss')
end
local function pulse(foe,raw)
    local before=foe.unit:get_hp()
    f:step(10)
    local loss=before-foe.unit:get_hp()
    near(loss,raw,'actual ten-tick burn')
    return loss
end
for _,hero in ipairs(h) do
    to_level(hero,orb,7)
    assert(Build.attune(hero.build,orb,7,'EL_1'))
    to_level(hero,other,7)
    expect_slots(hero,1,0)
    preview(hero,2,10)
end
local foe,cast=shoot(owner,90,0)
assert(cast.snapshot.element_damage_bonus_pct==0)
natural('own',{ITEM,'RL_014'});pick(1,ITEM);pick(2,'RL_014')
expect_slots(owner,1,10);expect_slots(peer,1,0)
contact(foe,16)
local baseline=pulse(foe,16/3)
pulse(foe,baseline);pulse(foe,baseline)
c.remove(foe,'measured')
print(('MEASURE pre-acquisition flight: direct=16, burn=%.9f x3 after acquisition'):format(baseline))

foe,cast=shoot(owner,90,0)
assert(cast.snapshot.element_damage_bonus_pct==10)
assert(Build.preview_attune(owner.build,other,7,'EL_4'))
expect_slots(owner,1,10)
contact(foe,16)
local first=pulse(foe,baseline*1.1)
assert(Build.attune(owner.build,other,7,'EL_4'))
assert(not Build.attune(owner.build,other,7,'EL_4'))
expect_slots(owner,2,20)
pulse(foe,first);pulse(foe,first)
c.remove(foe,'measured')
foe,cast=shoot(owner,90,0)
assert(cast.snapshot.element_damage_bonus_pct==20)
contact(foe,16)
local second=pulse(foe,baseline*1.2)
pulse(foe,second);pulse(foe,second)
c.remove(foe,'measured')
print(('MEASURE level-7 fire orb: direct=16 throughout, one slot=%.9f x3, two slots across spells=%.9f x3; old burn stays at its original strength'):format(first,second))

assert(Build.attune(peer.build,other,7,'EL_4'))
expect_slots(peer,2,0)
preview(peer,2,20)
print('PASS before acquisition: card shows 每槽+10% 共+0%, 每槽+10% 共+10%, 每槽+10% 共+20% at zero, one and two cross-spell slots')
foe=shoot(peer,690,0)
contact(foe,16)
for _=1,3 do pulse(foe,baseline) end
c.remove(foe,'measured')
print(('PASS two equally attuned players: non-holder remains at %.9f per burn tick'):format(baseline))

for seat,hero in ipairs(h) do
    to_level(hero,orb,14)
    assert(Build.attune(hero.build,orb,14,'EL_4'))
    expect_slots(hero,3,seat==1 and 30 or 0)
    local x=90+600*(seat-1)
    foe=shoot(hero,x,0)
    local direct=c.spell_stats(hero,orb).damage
    contact(foe,direct)
    local state=c.elements.state(foe)
    assert(state.slow_percent==34 and state.last_knock.reason=='clear')
    near(foe.unit:get_attr('移动速度'),state.base_speed*.66,'actual slowed speed')
    near(foe.unit:get_point():get_x()-x,120,'actual knockback distance')
    local each=direct/3*(seat==1 and 1.3 or 1)
    for _=1,3 do pulse(foe,each) end
    f:step(10)
    near(foe.unit:get_attr('移动速度'),state.base_speed,'restored speed after 40 ticks')
    print(('MEASURE level-14 dual element seat=%d: direct=%.6f, burn=%.6f x3, slow=34%% for 40 ticks, clear knock=120 cm'):format(seat,direct,each))
    c.remove(foe,'measured')
end

-- An unfinished prior-round burn may never charge a newly registered enemy with a reused id.
foe=shoot(owner,90,0)
contact(foe,c.spell_stats(owner,orb).damage)
assert(#c.elements.state(foe).burns==1)
g.finish_round();c.finish_round();f.r=2;g.reset();c.clear('reset');f.t=0
c.set_autocast(false)
local fresh=f:hero(1)
local untouched=target(90,0)
while untouched.id<foe.id do untouched=target(90,0) end
assert(untouched.id==foe.id)
expect_slots(fresh,0,0)
assert(not g.has_relic(1,ITEM))
f:step(40)
assert(untouched.unit:get_hp()==10000 and #c.elements.state(untouched).burns==0)
print('PASS round cleanup removed prior ownership, slots and pending burn; new target retained all 10000 HP')
