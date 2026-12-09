-- Test-only template comparison, called solely from the stationary heap fixture.
local Templates=require 'mifa_enemy_templates'
local Probe={}

function Probe.new(ctx,hero)
    local zero={}
    for _,model in ipairs({203042,101479}) do
        local base=y3.object.unit[Templates.base]
        zero[model]=assert(base:new(nil,{model=model,vision_rng=0,vision_night=0})).key
        assert(zero[model]~=Templates.for_model(model))
    end
    -- Ten births per period. Each treatment receives 27 crawlers and 13 spitters.
    -- Long periods leave interior births unaffected by a preceding treatment's five retiring units.
    local order={'stock','zero','zero','stock','zero','stock','stock','zero'}
    local counts={stock=0,zero=0}
    local api={}
    function api.template(model,arm)
        return arm=='stock' and Templates.for_model(model) or zero[model]
    end
    function api.arm(ordinal)
        return assert(order[(ordinal-1)//10+1])
    end
    function api.read(u,model,point,arm,ordinal,enter,leave)
        local day,night=u:get_attr('白天视野'),u:get_attr('夜晚视野')
        local owner=u:get_owner():get_id()
        local opposing=hero:is_enemy(u)
        local visible=y3.player.get_by_id(1):is_visible(point)
        if ordinal>0 then counts[arm]=counts[arm]+1 end
        ctx.record('HEAP_VISION_UNIT',('ordinal=%d arm=%s model=%d key=%d native=%d owner=%d day=%.3f night=%.3f opposing=%d visible=%d alive=%d enter_ns=%d leave_ns=%d')
            :format(ordinal,arm,model,u:get_key(),u:get_id(),owner,day,night,opposing and 1 or 0,
                    visible and 1 or 0,u:is_alive() and 1 or 0,enter,leave))
        assert(u:get_model()==model and u:get_key()==api.template(model,arm) and owner==31 and u:is_alive(),'unexpected vision test unit')
        local good=arm=='zero' and day==0 and night==0 or arm=='stock' and day>0 and night>0
        assert(good,'native vision ranges did not change as requested')
    end
    function api.complete()
        return counts.stock==40 and counts.zero==40
    end
    return api
end

return Probe
