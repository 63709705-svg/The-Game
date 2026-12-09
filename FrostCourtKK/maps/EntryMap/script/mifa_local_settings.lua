-- These fields exist only on the local SDK Player wrapper, for the life of this room.
local Settings={}
local KEY='mifa.local.presentation'
local volume_steps={[100]=50,[50]=0,[0]=100}

local function stored(player)
    return player:storage_get(KEY)
end
local function editable(player)
    local prefs=stored(player)
    if not prefs then
        prefs={near=false,volume=100}
        player:storage_set(KEY,prefs)
    end
    return prefs
end
function Settings.read(player)
    local prefs=stored(player)
    return {near=prefs and prefs.near or false,volume=prefs and prefs.volume or 100,
        music=prefs and prefs.music,effects=prefs and prefs.effects}
end
function Settings.toggle_near(player)
    local prefs=editable(player)
    prefs.near=not prefs.near
    return prefs.near
end
local function apply_mix(player,prefs)
    GameAPI.set_background_music_volume(player.handle,prefs.music)
    GameAPI.set_battle_music_volume(player.handle,prefs.effects)
end
function Settings.restore_mix(player)
    local prefs=stored(player)
    if prefs and prefs.music~=nil then apply_mix(player,prefs) end
end
function Settings.cycle_volume(player)
    local prefs=editable(player)
    if not prefs.base_music then
        -- The SDK labels both getters as the initial device values, not mixer readback.
        prefs.base_music=GameAPI.get_bgm_volume()
        prefs.base_effects=GameAPI.get_battle_volume()
    end
    prefs.volume=volume_steps[prefs.volume]
    prefs.music=math.floor(prefs.base_music*prefs.volume/100+.5)
    prefs.effects=math.floor(prefs.base_effects*prefs.volume/100+.5)
    apply_mix(player,prefs)
    return prefs.volume
end
return Settings
