"""Build an isolated per-instance vortex retirement candidate. The normal game is read only."""
from pathlib import Path
import tempfile
HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
file=Path('maps/EntryMap/script/mifa_feedback.lua')
source=(PROJECT/file).read_text(encoding='utf-8')
edits=[
    ('        a,h=pcall(GameAPI.play_3d_sound_for_player,owner.handle,key,point.handle,30,0,0,true,loop,volume)',
     """        -- A retired background vortex must not be started later from the 3D voice queue.
        local ensure_play=not (loop and key==cues.vortex[1])
        a,h=pcall(GameAPI.play_3d_sound_for_player,owner.handle,key,point.handle,30,0,0,ensure_play,loop,volume)"""),
    ('        if stop_study and reason==\'pause\' and v.bus==\'ordinary\' then',
     """        if v.kind=='vortex' and v.sound.handle then
            -- Silence this owned instance before its immediate stop, including on preemption.
            local muted,mute_error=pcall(GameAPI.set_sound_volume,owner.handle,v.sound.handle,0)
            if not muted or (arg and arg.lua_mifa_capture=='yes') then
                world.record('FEEDBACK_VORTEX_MUTE',('viewer=%d token=%s reason=%s muted=%d detail=%s')
                    :format(owner:get_id(),v.token,reason,muted and 1 or 0,diagnostic(muted,mute_error)))
            end
        end
        if stop_study and reason=='pause' and v.bus=='ordinary' then""")]
for original,replacement in edits:
    assert source.count(original)==1,original
    source=source.replace(original,replacement)
out=Path(tempfile.gettempdir())/'MifaVortexImmediateRetirement'/file
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(source,encoding='utf-8')
print(out)
