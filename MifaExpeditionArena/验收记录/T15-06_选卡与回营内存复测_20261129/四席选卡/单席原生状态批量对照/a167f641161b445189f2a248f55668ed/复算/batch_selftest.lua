local ns,id=0,0
local defs={['禁止移动']=8,['无法控制']=16384,['动画定帧']=32,['禁止普攻']=1}
local records={}
local function pt(x,y) return {get_x=function() return x end,get_y=function() return y end} end
local function make(owner,pos)
    id=id+1;local u={id=id,states={},pos=pos,owner=owner,exists=true,alive=true}
    function u:add_state(s) self.states[s]=(self.states[s] or 0)+1 end
    function u:remove_state(s) self.states[s]=math.max(0,(self.states[s] or 0)-1) end
    function u:has_state(s) return (self.states[s] or 0)>0 end
    function u:add_multi_state(mask) for f,bit in pairs(defs) do if mask&bit~=0 then self:add_state(f) end end end
    function u:remove_multi_state(mask) for f,bit in pairs(defs) do if mask&bit~=0 then self:remove_state(f) end end end
    function u:stop() end
    function u:is_alive() return self.alive end
    function u:is_exist() return self.exists end
    function u:get_key() return 1 end
    function u:get_model() return 203042 end
    function u:play_animation() end
    function u:get_id() return self.id end
    function u:get_point() return self.pos end
    function u:get_owner() return self.owner end
    function u:kill_by(killer) self.alive=false end
    function u:remove() self.exists=false end
    function u:set_alert_range() end
    return u
end
python={debug_ns_timestamp=function() ns=ns+1000;return ns end}
y3={const={UnitEnumState=defs},player={get_by_id=function(id) return id end},object={unit={[7]={new=function()return {key=7} end}}},
    unit={create_unit=function(owner,key,pos) return make(owner,pos) end}}
local hero=make(1,pt(0,0))
local ctx={point=pt,training={state=function()return {can_start=true}end},hero=function()return hero end,
    record=function(k,v) records[k]=records[k] or {};table.insert(records[k],v) end}
package.loaded['mifa_native_scenario']={start=function(_,_,_,body) body(function()end,function(fn)assert(fn())end,function(k,v)assert(v,k)end) end}
package.loaded['mifa_enemy_templates']={base=7}
assert(loadfile('mifa_freeze_batch_check.lua'))().start(ctx)
assert(#records.FREEZE_PAIR==48 and #records.FREEZE_MASK==16 and #records.FREEZE_EDGE==2)
assert(records.FREEZE_STACK_RESULT[1]=='single=1 multi=1')
print('Reference counted mock: 48 measured freezes, 16 masks, death and removal, stacked external states.')
