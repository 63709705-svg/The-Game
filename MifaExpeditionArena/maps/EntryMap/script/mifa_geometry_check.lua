-- Geometry fixture shared by -CheckCombat and its offline SDK adapter.
local Geometry={}
local function display(v) return v and ('%.6f'):format(v) or 'unavailable' end
local function close(a,b) return a~=nil and b~=nil and math.abs(a-b)<.001 end
local function sdk(unit,record)
    local failed,seen={},{}
    local function read(name)
        if failed[name] then return nil end
        local ok,value=pcall(function()
            local n=unit.handle[name](unit.handle)
            return type(n)=='number' and n or assert(y3.helper.tonumber(n))
        end)
        if not seen[name] then
            record('GEOMETRY_SDK',('api=%s status=%s detail=%s'):format(name,ok and 'read' or 'unavailable',
                tostring(value):gsub('%s','_')))
            seen[name]=true
        end
        if ok then return value end
        failed[name]=true
    end
    local function scales()
        -- Read raw X/Y/Z because the SDK's Y/Z wrappers cross-map their native getters.
        return {x=read('api_get_x_scale'),y=read('api_get_y_scale'),z=read('api_get_z_scale'),
            unit=read('api_get_scale'),model=read('api_get_model_scale'),nav=read('api_get_unit_collision_radius')}
    end
    local function write(method,x,y,z)
        local ok,err
        if method=='axes' then ok,err=pcall(unit.set_unit_scale,unit,x,y,z)
        else ok,err=pcall(unit.set_scale,unit,x) end
        record('GEOMETRY_SDK',('api=%s status=%s input=%s,%s,%s detail=%s'):format(
            method=='axes' and 'api_set_unit_scale' or 'api_set_scale',ok and 'written' or 'unavailable',
            display(x),display(y),display(z),tostring(err):gsub('%s','_')))
        return ok
    end
    return scales,write
end
function Geometry.preflight(ctx)
    local read,write=sdk(ctx.hero.unit,ctx.record)
    local old=read()
    if old.x and old.y and old.z and write('axes',.6,.6,.6) then
        ctx.wait(2)
        local sample=read()
        assert(write('axes',old.x,old.y,old.z),'failed to restore native axes')
        ctx.wait(2)
        local restored=read()
        assert(close(restored.x,old.x) and close(restored.y,old.y) and close(restored.z,old.z),'native axes not restored')
        ctx.record('GEOMETRY_PREFLIGHT',('method=axes requested=0.600 axis_x=%s axis_y=%s axis_z=%s navigation=%s')
            :format(display(sample.x),display(sample.y),display(sample.z),display(sample.nav)))
        if close(sample.x,.6) and close(sample.y,.6) and close(sample.z,.6) then return 'axes' end
    end
    -- Both fixtures begin with a fresh template unit at overall multiplier 1 before any scale write.
    assert(old.nav and old.nav>0 and write('whole',.6),'native whole-unit fallback unavailable')
    ctx.wait(2)
    local sample=read()
    assert(write('whole',old.unit or 1),'failed to restore fresh whole-unit scale')
    ctx.wait(2)
    assert(close(read().nav,old.nav),'native navigation radius not restored')
    ctx.record('GEOMETRY_PREFLIGHT',('method=whole requested=0.600 unit_scale=%s navigation=%s original_nav=%s')
        :format(display(sample.unit),display(sample.nav),display(old.nav)))
    return 'whole'
end
function Geometry.run(ctx)
    local c,ai,g,hero=ctx.combat,ctx.enemies,ctx.growth,ctx.hero
    local u=hero.unit
    local method=ctx.method or Geometry.preflight(ctx)
    local scales,write=sdk(u,ctx.record)
    local original=scales()
    local function place(actor,x,y)
        actor.unit:stop()
        actor.unit:set_point(ctx.point(x,y),false)
    end
    local function spawn(x,y,locked)
        -- Spawn away from the test contact. Y3 navigation can still occupy the previous mob's tile.
        local mob,reason
        for _,p in ipairs({{720,0},{0,-320},{0,320}}) do
            mob,reason=ai.spawn(p[1],p[2],{fixture=true,kind='EN_001',pack_slot=1})
            if mob then break end
        end
        assert(mob,reason)
        if locked then mob.unit:add_state('禁止移动') end
        place(mob,x,y)
        return mob
    end
    local function measure(name,pass,details)
        local s=scales()
        ctx.record('GEOMETRY_PROBE',('case=%s method=%s axis_x=%s axis_y=%s axis_z=%s unit_scale=%s model_scalar=%s navigation=%s %s')
            :format(name,method,display(s.x),display(s.y),display(s.z),display(s.unit),display(s.model),display(s.nav),details))
        ctx.check(name,pass,details)
    end
    local function crawler(tag,d)
        place(hero,0,0)
        local mob=spawn(d,0,true)
        local before=u:get_hp()
        ai.set_ai(true)
        ctx.wait(21)
        ai.set_ai(false)
        local delta=before-u:get_hp()
        local measured=mob.unit:get_point():get_x()-u:get_point():get_x()
        measure(tag,math.abs(measured-d)<.01 and delta==(d<=110 and 6 or 0),
            ('kind=crawler requested=%.3f measured=%.9f limit=110 before=%.3f after=%.3f'):format(d,measured,before,u:get_hp()))
        c.remove(mob,'geometry')
    end
    local function shard(tag,d)
        place(hero,-800,0)
        local mob=spawn(0,350,true)
        local before=g.state().total
        assert(c.resolve('geometry.'..tag,'spell',hero,mob,mob.unit:get_hp()))
        local orb=assert(g.orbs()[1])
        assert(orb.id==mob.xp_orb_id)
        local early,early_reason=g.try_pickup(orb.id,hero.id)
        assert(not early and early_reason=='newborn')
        ctx.wait(1) -- Wait out birth protection with the owner still outside the pickup circle.
        place(hero,orb.x+d,orb.y)
        local measured=u:get_point():get_x()-orb.x
        local picked,reason=g.try_pickup(orb.id,hero.id)
        local expected=d<=240 and 'attracting' or 'out_of_range'
        measure(tag,math.abs(measured-d)<.01 and picked==(d<=240) and reason==expected and
            g.state().total==before and not g.paused(),
            ('kind=shard requested=%.3f measured=%.9f limit=240 birth=%s result=%s xp_before=%d xp_after=%d paused=%d')
            :format(d,measured,early_reason,tostring(reason),before,g.state().total,g.paused() and 1 or 0))
        g.clear_drops('geometry')
        c.remove(mob,'geometry')
    end
    local function spell(tag,radius,d)
        place(hero,0,0)
        local aim=spawn(480,0,true)
        local side=spawn(160,d,true)
        local before=side.unit:get_hp()
        local shot=assert(c.cast_spell(hero,'SP_003',aim))
        ctx.wait(12)
        local measured=side.unit:get_point():get_y()-u:get_point():get_y()
        local inside=d<=radius
        local loss=before-side.unit:get_hp()
        measure(tag,math.abs(measured-d)<.01 and math.abs(shot.radius-radius)<1e-6 and
            shot.hit_actor==(inside and side or aim) and math.abs(loss-(inside and shot.damage or 0))<.01,
            ('kind=spell requested=%.3f measured=%.9f limit=%.3f aim=%d probe=%d hit=%d before=%.3f after=%.3f')
            :format(d,measured,radius,aim.id,side.id,shot.hit_actor and shot.hit_actor.id or 0,before,side.unit:get_hp()))
        c.remove(side,'geometry');c.remove(aim,'geometry')
    end
    local function probe()
        c.select_role(hero.id,'CH_001')
        local base=c.spell_stats(hero,'SP_003').radius
        assert(math.abs(base-50)<1e-6)
        for _,scale in ipairs({1,.6}) do
            local tag=scale==1 and 'geometry_100' or 'geometry_060'
            assert(write(method,scale,scale,scale),'failed to set native scale')
            ctx.wait(1)
            local s=scales()
            local applied=method=='axes' and close(s.x,scale) and close(s.y,scale) and close(s.z,scale)
                or method=='whole' and (close(s.unit,scale) or close(s.nav,original.nav*scale))
            measure(tag,applied,('kind=model requested=%.3f'):format(scale))
            if ctx.picture then
                place(hero,0,0)
                u:set_facing(0,0)
                u:set_hp(u:get_attr('最大生命'))
                ctx.wait(32) -- Let the follow camera settle and the previous impact effects expire.
                local file=ctx.picture(scale==1 and 'geometry_scale_100' or 'geometry_scale_060')
                if file then ctx.record('GEOMETRY_CAPTURE',('method=%s requested=%.3f file=%s x=%.3f y=%.3f facing=%.3f')
                    :format(method,scale,file,u:get_point():get_x(),u:get_point():get_y(),u:get_facing())) end
            end
            for i,offset in ipairs({-1,0,1}) do crawler(tag..'_hit'..i,110+offset) end
            for i,offset in ipairs({-1,0,1}) do shard(tag..'_shard'..i,240+offset) end
            for i,offset in ipairs({-1,0,1}) do spell(tag..'_spell'..i,base,base+offset) end
        end
        assert(c.apply_upgrade(hero,'UG_007',2))
        local upgraded=c.spell_stats(hero,'SP_003').radius
        measure('geometry_spell_upgrade',math.abs(upgraded-54.8)<1e-6,
            ('kind=spell_upgrade base=%.3f upgraded=%.3f card=UG_007 tier=2'):format(base,upgraded))
        for i,offset in ipairs({-1,0,1}) do spell('geometry_upgrade_spell'..i,upgraded,upgraded+offset) end
        crawler('geometry_upgrade_hit_out',111)
        shard('geometry_upgrade_shard_out',241)
    end
    local ok,err=pcall(probe)
    assert(write(method,method=='axes' and original.x or original.unit or 1,original.y,original.z),'scale restore failed')
    ctx.wait(1)
    local s=scales()
    local restored=true
    for key,value in pairs(original) do if not close(s[key],value) then restored=false end end
    measure('geometry_restored',restored and original.nav~=nil
        and #c.projectiles()==0 and #g.orbs()==0,
        ('kind=restore original_axes=%s,%s,%s original_unit=%s original_model=%s original_nav=%s shots=%d orbs=%d')
        :format(display(original.x),display(original.y),display(original.z),display(original.unit),display(original.model),display(original.nav),#c.projectiles(),#g.orbs()))
    if not ok then error(err,0) end
end
return Geometry
