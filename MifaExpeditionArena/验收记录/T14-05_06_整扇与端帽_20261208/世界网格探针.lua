-- Run the project's existing renderer regressions against the isolated model candidate.
local candidate=assert(os.getenv('MIFA_FAN_PROBE_VIEW'))
local composite=os.getenv('MIFA_FAN_PROBE_COMPOSITE')=='1'
if composite then
    local module_path=candidate:gsub('mifa_boss_attacks_view.lua$','mifa_boss_fan_world.lua')
    package.loaded.mifa_boss_fan_world=assert(loadfile(module_path))()
end
local path='playtest_assets/test_boss_attacks_offline.lua'
local f=assert(io.open(path,'rb'))
local code=f:read('*a');f:close()
local needle='package.loaded.mifa_boss_attacks_view=nil'
local start,stop=assert(code:find(needle,1,true))
code=code:sub(1,start-1)..'package.loaded.mifa_boss_attacks_view=assert(loadfile('..string.format('%q',candidate)..'))()'..code:sub(stop+1)
code=code..[[
local created,deleted,last_angle=0,0,nil
local loadable=true
local records={}
GameAPI.create_model_on_point=function(key,pos,angle)
    assert(key==134298761 and pos:get_x()==3110 and pos:get_y()==1300)
    if not loadable then return nil end
    created=created+1;last_angle=angle
    return {live=true}
end
GameAPI.delete_model_entity=function(model)
    assert(model.live);model.live=false;deleted=deleted+1
end
Fix32=function(v)return v end
GameAPI.create_deco=function(pos,key,angle,height)
    assert(key==201398761 and height==0)
    return GameAPI.create_model_on_point(134298761,pos,angle)
end
GameAPI.delete_deco=GameAPI.delete_model_entity
y3.destructible={create_destructible=function(key,pos,angle,sx,sy,sz,height)
    assert(key==201398762 and sx==1 and sy==1 and sz==1 and height==0)
    local prop=GameAPI.create_model_on_point(134298761,pos,angle)
    if prop then
        local flag=function()return false end
        prop.can_be_attacked,prop.can_be_ability_target,prop.can_be_selected,prop.can_be_collected=flag,flag,flag,flag
        prop.remove=GameAPI.delete_model_entity
    end
    return prop
end}
render=require('mifa_boss_attacks_view').new{point=point,record=function(name,msg)
    if name=='BOSS_FAN_WORLD' then records[#records+1]=msg end
end}
prewarm(80)
local function show_world_fan(angles,phase,clipped)
    local lanes={}
    for i,deg in ipairs(angles) do
        local s=lane(deg)
        s.stage,s.group,s.id=phase,55,i
        if clipped and i==1 then s.span=811 end
        render.warning(s);lanes[i]=s
    end
    render.reveal_fan()
    return lanes
end
for _,case in ipairs({
    {{-24,0,24},1,false,true}, {{-24,0,24},1,true,false},
    {{-38,-18,0,18,38},2,false,false}, {{-24,0,24},1,false,false}
}) do
    if #records>0 and not case[3] and #case[1]==3 and not case[4] then loadable=false end
    local before_c,before_d=created,deleted
    local lanes=show_world_fan(case[1],case[2],case[3])
    assert(created-before_c==(case[4] and 1 or 0))
    local layered=os.getenv('MIFA_FAN_PROBE_COMPOSITE')=='1'
    assert(lanes[1].group_ui.root.parent.visible==(layered or not case[4]),'unexpected HUD visibility')
    if case[4] then
        assert(math.abs(math.abs(last_angle+(layered and 90 or 0))-180)<.00001)
        if layered then
            width,height=1920,1080
            for _,s in ipairs(lanes) do render.draw(s);assert(s.edges[1].image==106329) end
            render.release_warning(lanes[2])
            assert(deleted-before_d==1 and lanes[1].group_ui.root.parent.visible and lanes[3].group_ui.root.visible)
        end
    end
    for _,s in ipairs(lanes) do render.release_warning(s) end
    assert(deleted-before_d==created-before_c)
end
render.clear_warning_pool()
assert(created==deleted and #records==2)
for _,w in ipairs(widgets) do assert(w==root or w.removed) end
print('Probe: native object only for 3 x 1830 cm, 47 cm radius; clipped 811 cm, 5-way and missing-model use projected HUD; one model destroyed exactly once.')
if os.getenv('MIFA_FAN_PROBE_COMPOSITE')=='1' then
    print('Composite: official 106329 HUD stayed visible; camera reprojection, member cancellation, subsequent release and pooled cleanup passed.')
end
]]
assert(load(code,'@'..path))()
