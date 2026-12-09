-- Private two-seat firing controls. All warnings, flights, damage and removals are native game rules.
local Check={}
local Spitter=require 'mifa_spitter'
local baseline=require 'mifa_cross_expected_original'
local function pos(unit)
    local point=unit:get_point()
    return point:get_x(),point:get_y()
end

function Check.start(ctx)
    local events={}
    local watch={SPIT_WARN=true,SPIT_FIRE=true,SPIT_END=true,DAMAGE_APPLIED=true}
    local function by(kind,key)
        for _,row in ipairs(events[kind] or {}) do
            if row.key==key then return row end
        end
    end
    local function screenshot(name)
        y3.player.with_local(function(p)
            GameAPI.screenshot_func_for_lua('MifaArenaCaptures',('cross_%s_p%d_%s'):format(ctx.run,p:get_id(),name),1280,720)
        end)
    end
    require('mifa_native_scenario').start(ctx,'CROSS',135,function(wait,await,check,owners)
        local enemies,c=ctx.enemies,ctx.combat
        owners('camp_ready',function(id)
            return #ctx.roster()==2 and ctx.round_view.inspect().visible and
                (ctx.role_selection.chosen(id) or ctx.role_view.inspect().visible)
        end)
        owners('choose_role',function(id)return ctx.role_selection.chosen(id) or ctx.role_view.test_native_click('CH_001') end)
        await(function()return ctx.training.state(1).can_start end,160,'roles_not_confirmed')
        wait(10)
        await(function()
            if ctx.training.phase()=='battle' then return true end
            y3.player.with_local(function(p) if p:get_id()==1 then ctx.round_view.test_native_click('start') end end)
        end,160,'camp_start')
        enemies.set_ai(false)
        enemies.set_spawning(false)
        c.set_autocast(false)
        local heroes={c.hero(1),c.hero(2)}
        local function hp(id)return heroes[id].unit:get_hp() end
        local function place(id,x,y)
            local unit=heroes[id].unit
            unit:stop()
            unit:set_point(ctx.point(x,y),false)
        end
        -- Search a walkable rectangular piece of the shipped map, keeping both locked rays clear of solid scenery and chests.
        local function site()
            for _,center in ipairs({{-710,-2560},{200,200},{-480,-1700},{1600,-1300},{2300,2000},{-3200,-1600}}) do
                local x,y=table.unpack(center)
                local ok=true
                for _,dy in ipairs({-72,0,72}) do
                    if not Spitter.can_aim(ctx.layout,x-192,y+dy,x+456,y+dy)
                        or not Spitter.can_aim(ctx.layout,x+192,y+dy,x-456,y+dy)
                        or not enemies.valid(x-192,y+dy,{fixture=true}) or not enemies.valid(x+192,y+dy,{fixture=true})
                        then ok=false end
                    for _,box in ipairs(ctx.chest and ctx.chest.targets() or {}) do
                        if math.abs(box.x-x)<500 and math.abs(box.y-y)<200 then ok=false end
                    end
                end
                if ok then return x,y end
            end
            error('missing_clear_shooting_site')
        end
        await(function()return c.targetable(heroes[1]) and c.targetable(heroes[2]) end,160,'heroes_not_targetable')
        local cx,cy=site()
        ctx.record('CROSS_CONFIG',('baseline=%d center_x=%d center_y=%d ai=0 autocast=0'):format(baseline and 1 or 0,cx,cy))
        local function run(label,other,offset)
            local y1,y2=cy+offset,cy-offset
            place(1,cx+456,y1)
            place(2,cx-456,y2)
            wait(6)
            local a1,why=enemies.spawn(cx-192,y1,{kind='EN_005',fixture=true})
            assert(a1,'source1_'..tostring(why))
            local a2,reason=enemies.spawn(cx+192,y2,{kind=other,fixture=true})
            assert(a2,'source2_'..tostring(reason))
            local keys={enemies.probe_lock(a1,heroes[1]),enemies.probe_lock(a2,heroes[2])}
            local h1,h2=hp(1),hp(2)
            local x1,ay1=pos(a1.unit)
            local x2,ay2=pos(a2.unit)
            check(label..'_spawn',a1.kind=='EN_005' and a2.kind==other and keys[1]~=keys[2]
                and by('SPIT_WARN',keys[1]) and by('SPIT_WARN',keys[2]),
                ('a=%s b=%s actor1=%d actor2=%d kind1=%s kind2=%s x1=%.3f y1=%.3f x2=%.3f y2=%.3f hp1=%.2f hp2=%.2f')
                :format(keys[1],keys[2],a1.id,a2.id,a1.kind,a2.kind,x1,ay1,x2,ay2,h1,h2))
            await(function()return by('SPIT_FIRE',keys[1]) and by('SPIT_FIRE',keys[2]) end,35,label..'_fire')
            local left,right=by('SPIT_FIRE',keys[1]),by('SPIT_FIRE',keys[2])
            assert(left.tick==right.tick and left.expires==right.expires, label..'_different_fire')
            local prev
            while ctx.tick()<=left.expires do
                local tick=ctx.tick()
                if prev~=tick then
                    prev=tick
                    local lanes=enemies.visible_lanes()
                    local loc={'gone','gone'}
                    for _,lane in ipairs(lanes) do
                        loc[lane.dx>0 and 1 or 2]=('%.3f,%.3f'):format(lane.x,lane.y)
                    end
                    ctx.record('CROSS_FRAME',('stage=%s dt=%d a=%s apos=%s b=%s bpos=%s hp1=%.3f hp2=%.3f')
                        :format(label,tick-left.tick,keys[1],loc[1],keys[2],loc[2],hp(1),hp(2)))
                    if tick==left.tick+5 then screenshot(label..'_inbound') end
                    if tick==left.tick+12 then screenshot(label..'_after') end
                end
                wait(1)
            end
            local l,r=assert(by('SPIT_END',keys[1]),label..'_end1'),assert(by('SPIT_END',keys[2]),label..'_end2')
            local duel=not baseline and label=='head'
            if duel then
                check(label..'_result',l.tick==r.tick and l.reason=='clash' and r.reason=='clash'
                    and l.detail==keys[2] and r.detail==keys[1] and h1==hp(1) and h2==hp(2)
                    and not by('DAMAGE_APPLIED',keys[1]) and not by('DAMAGE_APPLIED',keys[2]))
            else
                check(label..'_result',l.reason=='hit' and r.reason=='hit' and l.hit==1 and r.hit==2
                    and by('DAMAGE_APPLIED',keys[1]) and by('DAMAGE_APPLIED',keys[2]) and hp(1)<h1 and hp(2)<h2)
            end
            owners(label..'_local_receipt',function(id)
                local hx,hy=pos(heroes[id].unit)
                ctx.record('CROSS_OWNER',('stage=%s viewer=%d x=%.4f y=%.4f hp=%.3f a=%s b=%s live=%d')
                    :format(label,id,hx,hy,hp(id),keys[1],keys[2],#enemies.visible_lanes()))
                return true
            end)
            c.remove(a1,'cross_probe_clear')
            c.remove(a2,'cross_probe_clear')
            wait(5)
        end
        run('head','EN_012',0)
        run('offset','EN_012',72)
        run('same','EN_005',0)
    end)
    return function(kind,detail,_,tick)
        if not watch[kind] then return end
        local row={tick=tick}
        for k,v in (detail or ''):gmatch('([%w_]+)=([^%s]+)') do row[k]=tonumber(v) or v end
        local rows=events[kind] or {}
        rows[#rows+1]=row
        events[kind]=rows
    end
end
return Check

