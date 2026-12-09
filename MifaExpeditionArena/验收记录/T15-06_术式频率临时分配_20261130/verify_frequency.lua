-- Real November 29 schedules + an independent closed-loop combat trace with a simulated SDK.
local Build=require 'mifa_spell_build'
local Combat=require 'mifa_combat'
local function equal(a,b)
    if type(a)~=type(b) then return false end
    if type(a)=='number' then return string.pack('d',a)==string.pack('d',b) end
    if type(a)~='table' then return a==b end
    for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
    for k in pairs(b) do if a[k]==nil then return false end end
    return true
end

local function measure(state,n,fn)
    fn(state,'SP_013')
    collectgarbage('collect')
    collectgarbage('stop')
    local start=collectgarbage('count')
    local sum=0
    for _=1,n do sum=sum+fn(state,'SP_013') end
    local used=(collectgarbage('count')-start)*1024
    collectgarbage('restart')
    collectgarbage('collect')
    return used,sum
end
local function old_rate(s,id) return OldBuild.stats(s,id).frequency end
local function by_tick(list)
    local result={}
    for _,row in ipairs(list) do
        local tick=row[1]
        result[tick]=result[tick] or {}
        table.insert(result[tick],row)
    end
    return result
end
local function apply(B,s,row)
    if row[2]=='EL_1' or row[2]=='EL_4' then
        assert(B.attune(s,row[3],row[4],row[2]))
    else
        local ok,change=B.apply(s,row[2])
        assert(ok and change.after_rank==row[3],row[2])
    end
end
local function replay(n,r)
    local old,new=OldBuild.new(r.rank),Build.new(r.rank)
    local choices,casts=by_tick(r.change),by_tick(r.cast)
    local targets,amounts={},{}
    local old_balance,balance,reads,due,casts_checked=0,0,0,0,0
    local old_bytes,new_bytes,window=0,0,0
    local function measure_window()
        if window==0 then return end
        local a,x=measure(old,window,old_rate)
        local b,y=measure(new,window,Build.frequency)
        assert(x==y)
        old_bytes,new_bytes,window=old_bytes+a,new_bytes+b,0
    end
    for tick=1,r.stop do
        if Build.spell_level(new,'SP_013')>0 and tick~=r.dead then
            local prev=OldBuild.stats(old,'SP_013')
            local rate=Build.frequency(new,'SP_013')
            assert(equal(prev.frequency,rate))
            old_balance=old_balance+math.floor(prev.frequency*10000+.5)
            balance=balance+math.floor(rate*10000+.5)
            reads,window=reads+1,window+1
            assert(old_balance==balance)
            local fire=balance//200000
            due=due+fire
            if casts[tick] then
                assert(fire==#casts[tick],('r%d t%d unexpected native cast'):format(n,tick))
                for _,c in ipairs(casts[tick]) do
                    local st=Build.stats(new,'SP_013')
                    assert(equal(prev,st))
                    assert(st.spell_level==c[3] and math.abs(st.damage-c[4])<.0006 and math.abs(st.radius-c[5])<.006)
                    assert((st.elements[1] or 'none')==c[6] and (st.elements[2] or 'none')==c[7])
                    amounts[c[2]]={tick=tick,damage=st.damage,hits=0}
                    casts_checked=casts_checked+1
                end
            end
            old_balance,balance=old_balance%200000,balance%200000
        end
        if choices[tick] then
            measure_window()
            for _,row in ipairs(choices[tick]) do apply(OldBuild,old,row);apply(Build,new,row) end
        end
    end
    measure_window()
    assert(casts_checked==#r.cast)
    for _,h in ipairs(r.hit) do
        local a=assert(amounts[h[2]])
        assert(h[1]==a.tick+10*h[3] and h[3]>=1 and h[3]<=3)
        local key=h[2]..'.'..h[3]..'.'..h[4]
        assert(not targets[key]);targets[key]=true
        assert(math.abs(h[6]-math.max(0,h[5]-a.damage))<.016,('r%d t%d damage %.3f before %.2f after %.2f'):format(n,h[1],a.damage,h[5],h[6]))
        assert(math.abs((h[5]-h[7])-h[8])<.016)
        a.hits=a.hits+1
    end
    assert(#r.ended==#r.cast)
    for _,z in ipairs(r.ended) do assert(amounts[z[1]].hits==z[2]) end
    return {reads,due,casts_checked,#r.hit,old_bytes,new_bytes}
end

local function noop() end
local function yes() return true end
local function no() return false end
local function point(x,y)
    local p={get_x=function()return x end,get_y=function()return y end}
    p.handle=p
    function p:get_point_offset_vector(angle,distance)
        local a=math.rad(angle)
        return point(x+distance*math.cos(a),y+distance*math.sin(a))
    end
    return p
end
local function unit(x,y)
    local u={p=point(x,y),hp=100}
    u.event=function()return {remove=noop}end
    u.is_exist,u.is_alive,u.is_moving,u.can_walk_to,u.has_state=yes,yes,no,yes,no
    u.get_facing=function()return 0 end
    u.get_attr=function()return 100 end
    u.set_attr,u.stop,u.remove=noop,noop,noop
    function u:get_point()return self.p end
    function u:get_hp()return self.hp end
    function u:set_hp(v)self.hp=v end
    return u
end
local function closed_loop(module,build)
    -- The cardinal projectile module also captures Build when it is loaded.
    package.loaded.mifa_spell_build=build
    package.loaded.mifa_cardinal=nil
    y3={game={event=noop},particle={create=function()return {
        remove=noop,set_point=noop,set_height=noop,set_animation_speed=noop}end}}
    local tick,round,lines=0,1,{}
    local world={expanded_spells=true,tick=function()return tick end,round=function()return round end,
        point=point,fx=1,layout={contains=yes,obstacles={}},
        record=function(kind,detail)lines[#lines+1]=('%d/%d %s %s'):format(round,tick,kind,detail)end}
    local c=module.new(world)
    for r=1,2 do
        round,tick=r,0
        local h=c.register_hero({id=1,player={is_alive=yes},unit=unit(0,0)})
        c.register_enemy(unit(-120,0),'EN_001',1000000)
        c.register_enemy(unit(120,0),'EN_001',1000000)
        for _,id in ipairs({'SP_007','SP_013','SP_006','AU_014'}) do assert(c.apply_upgrade(h,id)) end
        for t=1,440 do
            tick=t
            if t==36 or t==83 or t==211 then assert(c.apply_upgrade(h,'UG_008')) end
            if t==95 then c.set_paused(true);for _=1,19 do c.step() end;c.set_paused(false) end
            if t==156 then c.set_ghost(h,true) end
            if t==167 then c.set_ghost(h,false) end
            if t==201 then c.set_autocast(false) end
            if t==210 then c.set_autocast(true) end
            if t==301 then c.begin_boss();c.register_boss(unit(100,0),1000000) end
            if t%15==0 and t<=195 then
                for _,id in ipairs({'SP_007','SP_013','SP_006'}) do assert(c.apply_upgrade(h,id)) end
            end
            c.step()
        end
        c.finish_round()
        c.clear('reset')
    end
    return lines
end

return function()
    local lines={_VERSION,'round reads scheduled native_casts native_direct_hits old_temp_B new_temp_B'}
    local total={0,0,0,0,0,0}
    for n,r in ipairs(nine) do
        local counts=replay(n,r)
        for i,v in ipairs(counts) do total[i]=total[i]+v end
        lines[#lines+1]=n..' '..table.concat(counts,' ')
    end
    lines[#lines+1]='TOTAL '..table.concat(total,' ')
    local comparisons=0
    for _,id in ipairs(Build.spells) do
        for level=1,14 do for speed=0,24 do for _,rank in ipairs({0,3}) do
            local s=Build.new(rank,true)
            if id~='SP_003' then table.insert(s.slots,id) end
            s[id],s.UG_008,s.UG_006,s.UG_007=level,speed,2,1
            if level>=7 then assert(Build.attune(s,id,7,'EL_1')) end
            if level==14 then assert(Build.attune(s,id,14,'EL_4')) end
            local prev,next=OldBuild.stats(s,id),Build.stats(s,id)
            assert(equal(prev,next) and equal(prev.frequency,Build.frequency(s,id)))
            comparisons=comparisons+1
        end end end
    end
    assert(not Build.frequency(Build.new(),'SP_006') and not Build.frequency(Build.new(),'unknown'))
    assert(equal(OldBuild.stats(Build.new()).frequency,Build.frequency(Build.new())))
    local a,b=closed_loop(OldCombat,OldBuild),closed_loop(Combat,Build)
    assert(#a==#b)
    local areas,hits,volleys={},{},0
    for i,line in ipairs(a) do
        assert(line==b[i],('event %d\n%s\n%s'):format(i,line,b[i]))
        local area=line:match(' AREA_CAST .-spell=(SP_%d+)')
        if area then areas[area]=(areas[area] or 0)+1 end
        local hit=line:match(' DAMAGE_APPLIED .-spell=(SP_%d+)')
        if hit then hits[hit]=(hits[hit] or 0)+1 end
        if line:find(' CARDINAL_VOLLEY ') then volleys=volleys+1 end
    end
    for _,id in ipairs(Build.spells) do assert((hits[id] or 0)>0,id) end
    lines[#lines+1]=('Full snapshots bit-equal=%d; old/new production combat events identical=%d.'):format(comparisons,#a)
    lines[#lines+1]=('Closed-loop casts mark=%d vortex=%d cardinal_volleys=%d; direct hits orb=%d mark=%d vortex=%d cardinal=%d.')
        :format(areas.SP_007,areas.SP_013,volleys,hits.SP_003,hits.SP_007,hits.SP_013,hits.SP_006)
    lines[#lines+1]='PASS'
    return table.concat(lines,'\n')
end
