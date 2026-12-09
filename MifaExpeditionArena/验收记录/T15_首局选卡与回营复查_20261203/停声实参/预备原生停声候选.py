"""Create a reviewable project-only diff. No production sources are written."""
import difflib
from pathlib import Path


HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
SCRIPT=HERE/"台架"/PROJECT.name/"maps/EntryMap/script"
FEEDBACK="mifa_feedback.lua"
SPANS="mifa_warm_sdk_spans.lua"
BOSS="mifa_boss_attacks_view.lua"
AUDIO_STUDY="mifa_choice_audio_study.lua"
STOP_STUDY="mifa_choice_stop_study.lua"
MEMORY_STUDY="mifa_resource_memory_check.lua"


def change(original,old,new,count):
    assert original.count(old)==count
    return original.replace(old,new)


def feedback_candidate(original):
    anchor="function Feedback.play_native(owner,key,point,volume,loop)"
    adapter="""-- Explicit immediate retirement for project-owned voices. Keep the SDK object untouched.
function Feedback.stop_native(owner,sound)
    return GameAPI.stop_sound(owner.handle,sound.handle,true)
end
function Feedback.stop_voice(owner,sound)
    if sound.handle then return Feedback.stop_native(owner,sound) end
    return sound:stop(owner,true) -- diagnostic proxy can cancel a pending playback
end
"""
    updated=change(original,anchor,adapter+anchor,1)
    return change(updated,"pcall(v.sound.stop,v.sound,owner,true)","pcall(Feedback.stop_voice,owner,v.sound)",1)


if __name__=="__main__":
    orig={name:(SCRIPT/name).read_text(encoding="utf8") for name in (FEEDBACK,SPANS,BOSS,AUDIO_STUDY,STOP_STUDY,MEMORY_STUDY)}
    native="require('mifa_feedback').stop_native"
    boss=change(orig[BOSS],"pcall(sound.stop,sound,owner,true)",f"pcall({native},owner,sound)",2)
    boss=change(boss,"pcall(playing[kind].stop,playing[kind],owner,true)",f"pcall({native},owner,playing[kind])",1)
    proxy=change(orig[AUDIO_STUDY],"                return request.sound:stop(player, immediate)",
                 f"                if immediate then return {native}(player,request.sound) end\n"
                 "                return request.sound:stop(player, immediate)",1)
    candidates={FEEDBACK:feedback_candidate(orig[FEEDBACK]),
                SPANS:change(orig[SPANS],"watch(y3.sound,'stop','audio_stop')",
                             "watch(require 'mifa_feedback','stop_native','audio_stop')",1),
                BOSS:boss,AUDIO_STUDY:proxy,
                STOP_STUDY:change(orig[STOP_STUDY],"pcall(e.voice.sound.stop,e.voice.sound,owner,true)",
                                  f"pcall({native},owner,e.voice.sound)",1),
                MEMORY_STUDY:change(orig[MEMORY_STUDY],"node.object:stop(owner,true)","Feedback.stop_native(owner,node.object)",1)}
    for name,text in candidates.items():
        (HERE/("候选_"+name)).write_text(text,encoding="utf8")
    chunks=[]
    for name,text in candidates.items():
        rel="MifaExpeditionArena/maps/EntryMap/script/"+name
        chunks.extend(difflib.unified_diff(orig[name].splitlines(True),text.splitlines(True),"a/"+rel,"b/"+rel))
    (HERE/"项目层原生立即停声候选.patch").write_text("".join(chunks),encoding="utf8")
