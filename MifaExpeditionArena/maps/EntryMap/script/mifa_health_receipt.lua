local Receipt = {}

-- SDK rounding changes the HP actually restored. Only the budget exceeding the HP cap is overflow.
function Receipt.heal_fields(base, multiplier, requested, before, after, maximum)
    local overflow = math.max(0, requested - math.max(0, maximum - before))
    return (' heal_base=%.9f heal_multiplier=%.9f heal_requested=%.9f heal_restored=%.9f heal_overflow=%.9f')
        :format(base, multiplier, requested, after - before, overflow)
end

return Receipt
