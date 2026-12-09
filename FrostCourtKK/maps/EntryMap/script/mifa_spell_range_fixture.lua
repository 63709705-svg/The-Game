-- Historical damage/cadence rooms use prescribed rank-one spells at short XP intervals.
-- Only their reward driver sees this adapter. Combat and saved player state are untouched.
local Fixture={}

function Fixture.reward_combat(combat,record)
    record('SPELL_RANGE_FIXTURE','slot_rules=prescribed starting_spell_level=1')
    return setmetatable({
        is_slot_unlock_level=function() return false end,
        preview_upgrade=function(hero,id,tier) return combat.preview_upgrade(hero,id,tier) end,
        apply_upgrade=function(hero,id,tier) return combat.apply_upgrade(hero,id,tier) end,
    },{__index=combat})
end

return Fixture
