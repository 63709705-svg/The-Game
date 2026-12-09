-- Diagnostic-only. Schedule the physical card update independently of the existing world pause.
local Display = {}
local function now()
    return assert(math.tointeger(tonumber(tostring(python.debug_ns_timestamp()))))
end

-- Both arms read the same native panel background and each actionable button.
local function controls(panel)
    local checked, visible = 1, 0
    if panel.nodes[1].w:is_visible() then visible = 1 end
    for _, entry in ipairs(panel.buttons) do
        checked = checked + 1
        if entry.button:is_visible() then visible = visible + 1 end
    end
    return visible, checked
end
function Display.new(record)
    local sequence, pause_sequence, reward_in_pause = 0, 0, 0
    local current, open_pause = nil, false
    local study = {}
    local function mark(stage, visible, checked, start)
        local stamp = now()
        record('NATURAL_CHOICE_DISPLAY',
            ('stage=%s arm=%s sequence=%d pause_sequence=%d reward_in_pause=%d seat=%d token=%s counter_ns=%d due_ns=%d click_after_ns=%d visible_controls=%d inspected_controls=%d probe_ns=%d')
            :format(stage, current.arm, sequence, pause_sequence, reward_in_pause, current.seat, current.token, stamp, current.due, current.click_after,
                    visible or 0, checked or 0, start and stamp - start or 0))
    end
    function study.pause_closed()
        if current and not current.clicked then mark('closed_without_local_click') end
        current, open_pause = nil, false
    end
    function study.open(seat, key, feedback, clear, panels)
        if not current or current.token ~= key then
            if current and not current.clicked then mark('superseded') end
            sequence = sequence + 1
            if not open_pause then
                pause_sequence = pause_sequence + 1
                reward_in_pause, open_pause = 0, true
            end
            reward_in_pause = reward_in_pause + 1
            local delayed = (pause_sequence + seat + reward_in_pause - 1) % 2 == 0
            local stamp = now()
            current = {seat=seat, token=key, arm=delayed and 'delayed' or 'immediate',
                       due=stamp + (delayed and 350000000 or 0), click_after=stamp + 1400000000}
            mark('intent')
            if feedback then feedback.cue('choice_open', nil, seat, key) end
            mark('cue_return')
            local start = now()
            clear()
            local visible, checked = 0, 0
            for _, panel in pairs(panels) do
                local active, count = controls(panel)
                visible, checked = visible + active, checked + count
            end
            assert(visible == 0 and checked > 0, 'native choice controls are still showing before the scheduled build')
            mark('hidden', visible, checked, start)
        end
        return now() >= current.due
    end
    function study.visible(key, panel)
        if not current or current.token ~= key or current.shown then return end
        local start = now()
        local visible, checked = controls(panel)
        assert(checked >= 2 and visible == checked, 'scheduled card face did not become visible')
        current.shown = true
        mark('visible', visible, checked, start)
    end
    function study.input_ready(key)
        return current and current.token == key and current.shown and now() >= current.click_after
    end
    function study.request(key)
        assert(study.input_ready(key), 'native choice request before visibility or common click deadline')
        if not current.clicked then current.clicked = true; mark('request') end
    end
    return study
end
return Display
