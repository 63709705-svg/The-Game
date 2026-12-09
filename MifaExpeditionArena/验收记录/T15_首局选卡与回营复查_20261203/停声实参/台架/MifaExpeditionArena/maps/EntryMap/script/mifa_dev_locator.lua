-- Screen-space locator for inspecting the map at a scale where a unit is only a few pixels.
local Locator = {}
local marker, current, clock
local last_view

local function is_close(point, at, viewport_height)
    if y3.camera.get_attr_integer('focus_distance') >= 40 then return false end
    -- A wide field of view can reduce the unit to a few pixels even at a short distance.
    local function projected_dx(x, y)
        local reference = y3.point.create(x, y)
        local projection = GameAPI.api_world_pos_to_camera_pos_2d(reference.handle)
        return y3.point.get_by_handle(projection):get_x() - at:get_x()
    end
    local x, y = point:get_x(), point:get_y()
    local a, b = projected_dx(x+100, y), projected_dx(x, y+100)
    return math.sqrt(a*a+b*b) / viewport_height >= 0.040
end

local function update()
    if not current:is_exist() then
        marker:set_visible(false)
        return
    end
    local p = current:get_point()
    local at = y3.point.get_by_handle(GameAPI.api_world_pos_to_camera_pos_2d(p.handle))
    local width, height = y3.ui.get_window_width(), y3.ui.get_window_height()
    if width <= 0 or height <= 0 then return end
    local u, v = at:get_x() / width, at:get_y() / height
    local outside = u < 0 or u > 1 or v < 0 or v > 1
    if not outside and is_close(p, at, height) then
        marker:set_visible(false)
        last_view = nil
        return
    end
    -- Y3's 2D camera projection and absolute widget positions share window pixels.
    -- Only the label's padding needs conversion from design units.
    local scale = height / GameAPI.get_ui_resolution_y()
    local x = math.max(92*scale, math.min(width-92*scale, at:get_x()))
    local y = math.max(24*scale, math.min(height-32*scale, at:get_y()+20*scale))
    local view = outside and 'offscreen' or 'overview'
    if view ~= last_view then
        local id = marker.player:get_id()
        marker:set_text(outside and ('P%d · Home 回角色'):format(id) or ('P%d'):format(id))
    end
    marker:set_absolute_pos(x, y)
    marker:set_visible(true)
    last_view = view
end

function Locator.bind(player, hero)
    y3.player.with_local(function (viewer)
        if viewer:get_id() ~= player:get_id() then return end
        current = hero
        if not marker then
            marker = y3.ui.get_ui(viewer, 'GameHUD'):create_child('TextLabel')
            marker:set_anchor(0.5, 0.5)
            marker:set_ui_size(180, 32)
            marker:set_font_size(20)
            marker:set_text_alignment('中')
            marker:set_text_color(90, 255, 252)
            marker:set_visible(false)
            GameAPI.set_ui_comp_swallow(viewer.handle, marker.handle, false)
        end
        if not clock then clock = y3.ctimer.loop(0.10, update) end
    end)
end

return Locator
