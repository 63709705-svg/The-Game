local Trace = {}

-- Event IDs are scoped to a match. Archive operations may refer to a previous match.
function Trace.fields(world, message_id, parent_message_id, match_id)
    local match = match_id or ((world.run or 'local')..'.r'..world.round())
    return (' message_id=%s parent_message_id=%s match_id=%s'):format(message_id, parent_message_id or '-', match)
end

return Trace
