-- Optional natural-expedition control. A single synchronized arm applies to every seat.
local Pose = {}
local DELAY = 7
local FLAG = '动画定帧'
local MOVE = '禁止移动'
local CONTROL = '无法控制'

function Pose.new(record, tick)
    local seq = 0
    local active
    local api = {}
    local function mark(label, extra)
        record('NATURAL_POSE', ('stage=%s sequence=%d arm=%s steps=%d battle=%d counter_ns=%s %s')
            :format(label,seq,active.arm,active.steps,tick(),tostring(python.debug_ns_timestamp()),extra or ''))
    end
    local function inspect(label)
        local exist, immobile, locked, posed, players, enemies = 0,0,0,0,0,0
        for index,unit in ipairs(active.list) do
            if unit:is_exist() then
                exist=exist+1
                if active.roles[index]=='player' then players=players+1 end
                if active.roles[index]=='enemy' then enemies=enemies+1 end
                if unit:has_state(MOVE) then immobile=immobile+1 end
                if unit:has_state(CONTROL) then locked=locked+1 end
                if unit:has_state(FLAG) then posed=posed+1 end
            end
        end
        mark(label,('listed=%d exists=%d players=%d enemies=%d immobile=%d uncontrollable=%d posed=%d added=%d')
            :format(#active.list,exist,players,enemies,immobile,locked,posed,active.added))
        assert(exist==immobile and exist==locked, 'ordinary native pause locks missing')
        return exist,posed
    end
    local function apply()
        assert(active.tick==tick(), 'battle clock advanced before native pose hold')
        inspect('before')
        mark('apply_begin')
        for _,unit in ipairs(active.list) do
            if unit:is_exist() then
                unit:add_state(FLAG)
                active.balanced[unit]=(active.balanced[unit] or 0)+1
                active.added=active.added+1
            end
        end
        active.done=true
        mark('apply_end')
        local exist,posed=inspect('after')
        assert(exist==posed,'native pose lock did not reach every live target')
    end
    function api.begin()
        assert(not active)
        seq=seq+1
        local slot=(seq-1)%4
        active={arm=(slot==1 or slot==2) and 'delayed' or 'immediate',tick=tick(),steps=0,added=0,
                list={},roles={},balanced={},done=false}
        mark('open')
    end
    function api.hold(unit,role)
        unit:add_state(MOVE)
        unit:add_state(CONTROL)
        active.list[#active.list+1]=unit
        active.roles[#active.list]=role
        if active.done then
            unit:add_state(FLAG)
            active.balanced[unit]=(active.balanced[unit] or 0)+1
            active.added=active.added+1
            mark('late_unit')
        end
    end
    function api.ready()
        if active.arm=='immediate' then apply() else inspect('deferred') end
    end
    function api.step()
        assert(active and active.tick==tick(),'battle clock advanced during pause')
        active.steps=active.steps+1
        if not active.done and active.steps>=DELAY then apply() end
    end
    function api.begin_release()
        assert(active and active.tick==tick(),'battle clock advanced before pause release')
        inspect('release')
    end
    function api.release(unit)
        unit:remove_state(MOVE)
        unit:remove_state(CONTROL)
        if (active.balanced[unit] or 0)>0 then
            unit:remove_state(FLAG)
            active.balanced[unit]=active.balanced[unit]-1
        end
    end
    function api.finish()
        mark('closed')
        active=nil
    end
    return api
end

return Pose

