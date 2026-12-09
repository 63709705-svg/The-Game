-- OB_001 uses the strongest painted material in the rendered terrain cell under a living hero.
local tiles=require 'mifa_road_surface'
local Roles=require 'mifa_roles'
local Road={rate=.25,linger=20,material=tiles.material}

local row={}
local first=0
for _,band in ipairs(tiles.bands) do
    for y=first,band[1]-1 do row[y]=band end
    first=band[1]
end

function Road.contains(x,y)
    local i=math.floor((x-tiles.origin)/tiles.cell+.5)
    local j=math.floor((y-tiles.origin)/tiles.cell+.5)
    local spans=row[j]
    if not spans or i<0 or i>=tiles.count then return false end
    for s=2,#spans,2 do
        if i<spans[s] then return false end
        if i<spans[s+1] then return true end
    end
    return false
end

function Road.new(world,combat)
    local api={contains=Road.contains}
    local records={}
    local label,last_text,last_width,last_height

    local function paint()
        y3.player.with_local(function(viewer)
            local rec=records[viewer:get_id()]
            local text
            if rec then
                text=rec.expires and ('石道余速  +%d%%  ·  %.1f秒'):format(rec.percent,
                    math.ceil(math.max(0,rec.expires-world.tick())/2)/10) or rec.road_text
            end
            if not text then
                if label and last_text then label:set_visible(false) end
                last_text=nil
                return
            end
            local w,h=y3.ui.get_window_width(),y3.ui.get_window_height()
            if w<=0 or h<=0 then return end
            if not label then
                label=y3.ui.get_ui(viewer,'GameHUD'):create_child('TextLabel')
                label:set_anchor(.5,.5)
                label:set_ui_size(340,40)
                label:set_font_size(23)
                label:set_text_alignment('中','中')
                label:set_text_color(189,242,216)
                label:set_intercepts_operations(false)
            end
            if last_width~=w or last_height~=h then
                label:set_absolute_pos(w/2,99*h/GameAPI.get_ui_resolution_y())
                last_width,last_height=w,h
            end
            if last_text~=text then
                label:set_text(text)
                label:set_visible(true)
                last_text=text
            end
        end)
    end

    function api.inspect()
        return {visible=label and label:is_visible() or false,text=last_text or ''}
    end
    function api.state(actor)
        if type(actor)=='number' then actor=combat.hero(actor) end
        local rec=actor and records[actor.id]
        if rec and rec.actor~=actor then rec=nil end
        local base,speed,x,y=0,0,0,0
        if actor and actor.unit:is_exist() then
            local p=actor.unit:get_point()
            x,y=p:get_x(),p:get_y()
            base=actor.unit:get_attr('移动速度','基础')
            speed=actor.unit:get_attr('移动速度')
        end
        local bonus=rec and rec.bonus or 0
        return {phase=rec and (rec.expires and 'linger' or 'road') or 'off',
            base=base,bonus=bonus,speed=speed,state_speed=speed-base-bonus,
            expires=rec and rec.expires or 0,inside=Road.contains(x,y),x=x,y=y}
    end
    local function log(actor,reason)
        local s=api.state(actor)
        world.record('ROAD_SPEED',('player=%d life=%d unit=%d reason=%s phase=%s x=%.2f y=%.2f painted=%d base=%.2f road=%.2f state=%.2f actual=%.2f expires=%d')
            :format(actor.id,actor.life,actor.unit:get_id(),reason,s.phase,s.x,s.y,s.inside and 1 or 0,
                s.base,s.bonus,s.state_speed,s.speed,s.expires))
    end
    function api.release(actor,reason)
        if type(actor)=='number' then actor=combat.hero(actor) end
        local rec=actor and records[actor.id]
        if not rec or rec.actor~=actor then return end
        records[actor.id]=nil
        if actor.unit:is_exist() then
            actor.unit:add_attr('移动速度',-rec.bonus,'增益')
            log(actor,reason or 'released')
        end
        paint()
    end
    function api.clear(reason)
        for id=1,4 do
            local rec=records[id]
            if rec then api.release(rec.actor,reason or 'reset') end
        end
    end
    function api.step()
        for id=1,4 do
            local actor,rec=combat.hero(id),records[id]
            if rec and (rec.actor~=actor or not combat.alive(actor)) then
                api.release(rec.actor,'inactive')
                rec=nil
            end
            if combat.alive(actor) then
                local p=actor.unit:get_point()
                local inside=Road.contains(p:get_x(),p:get_y())
                local reason
                if inside and not rec then
                    rec={actor=actor,bonus=0}
                    records[id]=rec
                    reason='enter'
                elseif rec and inside and rec.expires then
                    rec.expires=nil
                    reason='reenter'
                elseif rec and not inside and not rec.expires then
                    rec.expires=world.tick()+Road.linger
                    reason='exit'
                elseif rec and rec.expires and world.tick()>=rec.expires then
                    api.release(actor,'expired')
                    rec=nil
                end
                if rec then
                    local role=Roles.catalog[actor.role_id]
                    local percent=Road.rate*100+(role and role.road_speed_pct or 0)
                    if rec.percent~=percent then
                        rec.percent=percent
                        rec.road_text=('石道加速  +%d%%'):format(percent)
                    end
                    local bonus=actor.unit:get_attr('移动速度','基础')*percent/100
                    if bonus~=rec.bonus then
                        actor.unit:add_attr('移动速度',bonus-rec.bonus,'增益')
                        rec.bonus=bonus
                        reason=reason or 'base_changed'
                    end
                    if reason then log(actor,reason) end
                end
            end
        end
        paint()
    end
    return api
end

return Road
