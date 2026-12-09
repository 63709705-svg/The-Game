-- Trial roles are room choices. Permanent unlocks and skins belong to the account.
local Roles={default='CH_001',order={'CH_001','CH_002'},catalog={
    CH_001={name='闻烛',spell='SP_003',signature_size_pct=25,trait={card='UG_013',value=2,label='幸运 +%d'}},
    CH_002={name='赫照',spell='SP_018',signature_size_pct=33,hitbox_pct=-25,road_speed_pct=7,trait={card='UG_004',value=7,label='闪避 +%d%%'}},
}}
local channel='mifa_camp_role'
local ready_channel='mifa_camp_role_ready'

function Roles.new(ctx)
    local api={}
    local seats,revisions={},{}
    local sent_round,sent_revision,sent_role
    local gate,attempt,clock=nil,0,0
    function api.get(id) return seats[id] or Roles.default end
    function api.chosen(id) return seats[id]~=nil end
    function api.ready()
        if gate then return false end
        for id=1,4 do
            if not seats[id] and ctx.online(id) then return false end
        end
        return true
    end
    function api.party()
        local members={}
        for id=1,4 do
            if ctx.online(id) then members[#members+1]=('P%d %s'):format(id,seats[id] and Roles.catalog[seats[id]].name or '选人中') end
        end
        return table.concat(members,'　')
    end
    function api.locking() return gate~=nil end
    function api.send(id,round,role)
        if gate or ctx.phase()~='prepare' or round~=ctx.round() or not ctx.online(id) or not Roles.catalog[role] then return false end
        if sent_round~=round then sent_round,sent_revision=round,revisions[id] or 0 end
        sent_revision,sent_role=math.max(sent_revision,revisions[id] or 0)+1,role
        y3.sync.send(channel,{round=round,role=role,revision=sent_revision})
        return true
    end
    local function apply(id,role,revision)
        ctx.apply(id,role)
        seats[id],revisions[id]=role,revision
    end
    local function valid(data,source)
        return source and type(data)=='table' and Roles.catalog[data.role] and math.type(data.revision)=='integer'
            and data.revision>=0 and data.round==ctx.round() and ctx.phase()=='prepare' and ctx.online(source:get_id())
    end
    y3.sync.onSync(channel,function(data,source)
        if not valid(data,source) then return end
        local id=source:get_id()
        local ok=data.revision>(revisions[id] or 0) and not (gate and gate.ack[id])
        if ok then apply(id,data.role,data.revision) end
        ctx.record('ROLE_SELECT',('player=%d role=%s starter=%s accepted=%d revision=%d'):format(
            id,data.role,Roles.catalog[data.role].spell,ok and 1 or 0,revisions[id] or 0))
    end)
    -- Each peer freezes its local buttons on receipt of the host's start, then
    -- acknowledges its last click. This also covers a role packet still in flight.
    function api.start(commit)
        if not api.ready() then return false end
        attempt=attempt+1
        gate={id=attempt,round=ctx.round(),ack={},commit=commit,deadline=clock+100}
        y3.player.with_local(function(p)
            local id=p:get_id()
            if not ctx.online(id) then return end
            local revision,role=revisions[id] or 0,api.get(id)
            if sent_round==gate.round and sent_revision>revision then revision,role=sent_revision,sent_role end
            y3.sync.send(ready_channel,{round=gate.round,attempt=gate.id,role=role,revision=revision})
        end)
        return true
    end
    y3.sync.onSync(ready_channel,function(data,source)
        if not gate or not valid(data,source) or data.attempt~=gate.id then return end
        local id=source:get_id()
        if gate.ack[id] or data.revision<(revisions[id] or 0) then return end
        if data.revision>(revisions[id] or 0) then apply(id,data.role,data.revision) end
        if api.get(id)==data.role then gate.ack[id]=true end
    end)
    function api.step()
        clock=clock+1
        if not gate then return end
        for id=1,4 do
            if ctx.online(id) and not gate.ack[id] then
                if clock>=gate.deadline then
                    ctx.record('ROLE_START_TIMEOUT',('attempt=%d missing=%d'):format(gate.id,id))
                    gate=nil
                end
                return
            end
        end
        local commit=gate.commit
        gate=nil
        commit()
    end
    return api
end
return Roles
