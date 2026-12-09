-- Exercise the complete wall sampler with deterministic keyboard stops and native path endpoints.
local check = require 'mifa_wall_check'
local layout = require 'mifa_map_layout'
local probes = layout.wall_probes()
local results = {}
local old_y3,old_api,old_arg = y3,GameAPI,arg
local function point(x,y)
    local p={get_x=function() return x end,get_y=function() return y end}
    p.handle=p
    return p
end
local callback,side
local pos=point(0,0)
local hero={}
function hero:get_point() return pos end
function hero:set_point(p) pos=p end
function hero:stop() end
function hero:move_to_pos(destination)
    local probe=probes[side]
    local dx,dy=probe[3],probe[4]
    assert(destination:get_x()==pos:get_x()+dx*650 and destination:get_y()==pos:get_y()+dy*650)
    if side==1 then pos=point(5472,-1370)       -- inside after turning the north corner
    elseif side==4 then pos=point(-2300,-5315)  -- inside after turning the west corner
    else
        -- South penetrates the solid face by 21 cm. East is 25 cm beyond the outer face.
        local beyond=side==2 and 21 or layout.wall_thickness+25
        pos=point(pos:get_x()+dx*(40+beyond),pos:get_y()+dy*(40+beyond))
    end
end
arg={}
y3={
    player={get_by_id=function() return {} end},
    point={create=point,get_by_handle=function(p) return p end},
    camera={get_attr_real=function() return 0 end},
    timer={loop=function(_,fn) callback=fn; return {} end},
}
GameAPI={api_world_pos_to_camera_pos_2d=function(p) return p end}
local ctx={
    run='offline',layout=layout,bounds=layout.bounds,
    mode=function() return 'manual' end,hero=function() return hero end,
    set_local_key=function(_,pressed)
        if pressed and side then
            local probe=probes[side]
            pos=point(pos:get_x()+260*probe[3],pos:get_y()+260*probe[4])
        end
    end,
    record=function(event,description)
        if event=='WALL_CHECK' then
            local fields={}
            for key,value in description:gmatch('(%w[%w_]*)=(%S+)') do fields[key]=value end
            results[fields.side]=fields
        end
    end,
}
check.start(ctx)
for t=1,559 do
    if t>=80 then side=(t-80)//120+1 end
    callback()
end
y3,GameAPI,arg=old_y3,old_api,old_arg
for _,name in ipairs({'north','west'}) do
    local row=assert(results[name])
    assert(row.pass=='1' and tonumber(row.native_axis_gap)<-20 and tonumber(row.native_gap)>0)
    assert(layout.contains(tonumber(row.axis_x),tonumber(row.axis_y)))
end
assert(results.south.pass=='0' and tonumber(results.south.native_gap)==-21)
assert(results.east.pass=='0' and tonumber(results.east.native_gap)==-89)
assert(check.perimeter_gap(layout,5448+20,-1820)==-20)
for _,name in ipairs({'north','south','east','west'}) do
    local row=results[name]
    print(('WALL_OFFLINE side=%s gap=%s axis=%s pass=%s'):format(name,row.native_gap,row.native_axis_gap,row.pass))
end
print('WALL_OFFLINE PASS bends=2 rejected_penetrations=2')
