local time=0
python={debug_ns_timestamp=function() time=time+10000;return time end}
local battle=142
local log={}
local study=assert(loadfile('mifa_choice_pose_study.lua'))().new(function(k,v) assert(k=='NATURAL_POSE');log[#log+1]=v end,function()return battle end)
local function unit(prior)
    local u={states={},live=true}
    if prior then u.states['动画定帧']=1 end
    function u:is_exist() return self.live end
    function u:add_state(s) self.states[s]=(self.states[s] or 0)+1 end
    function u:remove_state(s) assert((self.states[s] or 0)>0);self.states[s]=self.states[s]-1 end
    function u:has_state(s) return (self.states[s] or 0)>0 end
    return u
end
local units={unit(),unit(true),unit()}
local arms={'immediate','delayed','delayed','immediate','immediate','delayed'}
for sequence,arm in ipairs(arms) do
    study.begin()
    for i,u in ipairs(units) do study.hold(u, i==1 and 'player' or 'enemy') end
    study.ready()
    assert(log[#log]:match('arm='..arm))
    assert(log[#log]:match('players=1 enemies=2'))
    local early=sequence==6
    for step=0,(early and 2 or 9) do
        for i,u in ipairs(units) do
            assert(u:has_state('禁止移动') and u:has_state('无法控制'))
            assert((u.states['动画定帧'] or 0)==(i==2 and 1 or 0)+((arm=='immediate' or step>=7) and 1 or 0))
        end
        if step<(early and 2 or 9) then study.step() end
    end
    local late=unit(false)
    study.hold(late,'player')
    assert(late:has_state('动画定帧')==not early)
    study.begin_release()
    for _,u in ipairs(units) do study.release(u) end
    study.release(late)
    study.finish()
    assert(not late:has_state('动画定帧'))
    for i,u in ipairs(units) do
        assert(not u:has_state('禁止移动') and not u:has_state('无法控制'))
        assert(u:has_state('动画定帧')==(i==2))
    end
    battle=battle+113
end
print('Six ABBA pauses verified, including an already-posed unit, late arrival, early release and all native lock counts.')

