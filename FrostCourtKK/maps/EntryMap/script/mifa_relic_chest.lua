-- OB_014 field prototype. Distances are centimetres, time is the 20 Hz battle clock.
local Chest={rules={first_tick=1200,period=2400,hp=16,radius=60,open_radius=120}}
local MODEL,TEMPLATE=100065,201339863
local offsets={{500,0},{0,500},{-500,0},{0,-500},{380,380},{-380,380},{-380,-380},{380,-380}}

function Chest.new(world,combat)
    local api={}
    local rules=Chest.rules
    local boxes,opened,pending,spent_shots={},{},{},{}
    local natural,serial,next_tick,closed=nil,0,rules.first_tick,false
    local function legal(x,y,start,hero,occupied)
        local pad=rules.open_radius
        if not world.layout.contains(x,y,pad) then return false end
        for _,rock in ipairs(world.layout.obstacles) do
            if (x-rock.x)^2+(y-rock.y)^2<=(rock.radius+pad)^2 then return false end
        end
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then
                local p=h.unit:get_point()
                if (x-p:get_x())^2+(y-p:get_y())^2<=pad^2 then return false end
            end
        end
        for _,p in ipairs(occupied) do
            if (x-p:get_x())^2+(y-p:get_y())^2<=pad^2 then return false end
        end
        for _,chest in ipairs(boxes) do
            if (x-chest.x)^2+(y-chest.y)^2<=(2*pad)^2 then return false end
        end
        return hero.unit:can_walk_to(start,world.point(x,y))
    end
    local function site()
        local occupied={}
        for _,actor in ipairs(combat.spell_targets()) do
            if actor.team~='hero' then occupied[#occupied+1]=actor.unit:get_point() end
        end
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then
                local p=h.unit:get_point()
                for _,d in ipairs(offsets) do
                    local x,y=math.floor(p:get_x()+d[1]+.5),math.floor(p:get_y()+d[2]+.5)
                    if legal(x,y,p,h,occupied) then return x,y end
                end
            end
        end
    end
    local function spawn(parent)
        local x,y=site()
        if not x then return false end
        local p=world.point(x,y)
        local u=y3.unit.create_unit(y3.player.get_by_id(31),TEMPLATE,p,0)
        if not u then return false end
        u:set_point(p,false)
        u:replace_model(MODEL)
        u:set_scale(.55)
        u:set_name(parent and '续铭匣 · 靠近开启' or '铭物匣 · 靠近开启')
        u:set_name_show_type('单位名')
        u:set_attr('最大生命',rules.hp)
        u:set_attr('生命恢复',0)
        u:set_attr('百分比生命恢复',0)
        u:set_hp(rules.hp)
        u:set_blood_bar_type(65537)
        u:set_alert_range(0)
        for _,flag in ipairs({'禁止普攻','禁止移动','禁止施法','无法被攻击','无敌'}) do u:add_state(flag) end
        y3.game.set_object_color(u,240,181,70,80)
        if not parent then serial=serial+1 end
        local chest={id=parent and parent..'_extra' or 'ob014_'..serial,round=world.round(),x=x,y=y,unit=u,
            hp=rules.hp,max_hp=rules.hp,radius=rules.radius,source=parent and 'extra' or 'natural',parent_id=parent}
        boxes[#boxes+1]=chest
        if not parent then natural=chest end
        world.record('CHEST_SPAWN',('object=OB_014 id=%s x=%d y=%d hp=%d radius=%d open_radius=%d unit=%d source=%s parent=%s')
            :format(chest.id,x,y,rules.hp,rules.radius,rules.open_radius,u:get_id(),chest.source,parent or '-'))
        return true
    end
    local function finish(index,outcome,seat)
        local chest=table.remove(boxes,index)
        if chest==natural then natural=nil end
        if chest.unit:is_exist() then chest.unit:remove() end
        world.record('CHEST_END',('id=%s outcome=%s opener=%d hp=%d x=%d y=%d source=%s parent=%s')
            :format(chest.id,outcome,seat or 0,chest.hp,chest.x,chest.y,chest.source,chest.parent_id or '-'))
        if outcome=='opened' then
            opened[chest.id]={source=chest.source}
            local ok=world.on_chest_open{round=chest.round,tick=world.tick(),id=chest.id,opener=seat,
                source=chest.source,parent_id=chest.parent_id}
            if ok==false then opened[chest.id]=nil end
        end
    end
    function api.request_extra(fact)
        if type(fact)~='table' or type(fact.chest_id)~='string' or math.type(fact.seat)~='integer'
            or fact.seat<1 or fact.seat>4 then return false,'bad_request' end
        local receipt=opened[fact.chest_id]
        local reason
        if fact.round~=world.round() then reason='wrong_round'
        elseif closed or world.tick()>=world.expedition.limit then reason='field_closed'
        elseif not receipt then reason='not_opened'
        elseif receipt.source~='natural' then reason='extra_source'
        elseif receipt.reserved then reason='duplicate_source' end
        if reason then
            world.record('CHEST_EXTRA_SKIP',('parent=%s seat=%d reason=%s'):format(fact.chest_id,fact.seat,reason))
            return false,reason
        end
        receipt.reserved=true
        pending[#pending+1]={parent=fact.chest_id,retry=world.tick()+1}
        world.record('CHEST_EXTRA_RESERVED',('parent=%s seat=%d pending=%d'):format(fact.chest_id,fact.seat,#pending))
        return true,'reserved'
    end
    function api.before_combat()
        local tick=world.tick()
        if closed or tick>=world.expedition.limit or (world.choice_paused and world.choice_paused()) then return end
        if tick>=next_tick then
            if natural or spawn() then
                next_tick=rules.first_tick+((tick-rules.first_tick)//rules.period+1)*rules.period
            else next_tick=tick+20 end
        end
        local i=1
        while i<=#pending do
            local order=pending[i]
            if tick>=order.retry and spawn(order.parent) then
                table.remove(pending,i)
            else
                if tick>=order.retry then
                    if not order.waiting then world.record('CHEST_EXTRA_WAIT','parent='..order.parent) end
                    order.waiting,order.retry=true,tick+20
                end
                i=i+1
            end
        end
    end
    function api.target() return boxes[1] end
    function api.targets() return boxes end
    function api.hit(chest,source,key,damage,round)
        if not chest or round~=world.round() or chest.round~=round
            or not source or source.team~='enemy' or source.round~=round or type(key)~='string'
            or type(damage)~='number' or damage<=0 or spent_shots[key] then return false end
        local index
        for i,c in ipairs(boxes) do if c==chest then index=i;break end end
        if not index then return false end
        spent_shots[key]=true
        local before=chest.hp
        chest.hp=math.max(0,before-damage)
        world.record('CHEST_HIT',('id=%s source=%d kind=%s shot=%s before=%d hp=%d damage=%d')
            :format(chest.id,source.id,source.kind,key,before,chest.hp,before-chest.hp))
        if chest.hp==0 then finish(index,'destroyed') else chest.unit:set_hp(chest.hp) end
        return true
    end
    local function opener(c)
        for seat=1,4 do
            local h=combat.hero(seat)
            if combat.alive(h) then
                local p=h.unit:get_point()
                if (p:get_x()-c.x)^2+(p:get_y()-c.y)^2<=rules.open_radius^2 then return seat end
            end
        end
    end
    function api.after_combat()
        local i=1
        while i<=#boxes do
            local c=boxes[i]
            if not c.unit:is_exist() or not c.unit:is_alive() then finish(i,'removed')
            else
                local seat=opener(c)
                if seat then finish(i,'opened',seat) else i=i+1 end
            end
        end
    end
    function api.clear(reason)
        closed=true
        while #boxes>0 do finish(#boxes,reason or 'clear') end
        for _,order in ipairs(pending) do
            world.record('CHEST_EXTRA_CANCEL',('parent=%s reason=%s'):format(order.parent,reason or 'clear'))
        end
        opened,pending,spent_shots={},{},{}
    end
    function api.reset(reason)
        api.clear(reason or 'reset')
        serial,next_tick,closed=0,rules.first_tick,false
    end
    function api.state() return {active=boxes[1],boxes={table.unpack(boxes)},pending=#pending,next_tick=next_tick} end
    return api
end
return Chest
