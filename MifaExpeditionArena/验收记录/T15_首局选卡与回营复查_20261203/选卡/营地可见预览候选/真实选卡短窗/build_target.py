"""Build the short-window variants from checksummed deployed bases, retaining normal suites."""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
EARLY=HERE.parent/'早期Tracy诊断'
PROJECT=HERE.parents[4]
def get(p,h):
    assert hashlib.sha256(p.read_bytes()).hexdigest()==h,p
    return p.read_text('utf8')
def edit(s,x,y):
    assert s.count(x)==1,x
    return s.replace(x,y)
def write(path,text):(HERE/path).write_bytes(text.encode())

ps=get(EARLY/'Playtest.ps1','ce1040fb743fddcccd595df52eb7df5c592ef24218816c729eeef7da4a7e847a')
ps=ps.replace('TraceEarlyChoiceProfile','TargetChoiceProfileLevel').replace('[switch]$TargetChoiceProfileLevel','[ValidateSet(3,5,7)][int]$TargetChoiceProfileLevel')
ps=edit(ps,"$options += ',lua_mifa_early_tracy@yes'",'$options += ",lua_mifa_target_tracy@$TargetChoiceProfileLevel"')
write('Playtest.ps1',ps)
lua=get(HERE.parent/'首牌短诊断/正式与预览底版/mifa_natural_party_check.lua','5c08efae46301ca30f7286a13939e23f0bd62b8bb9697e0ed98351a2a5550f1e')
lua=edit(lua,'    local balances={0,0,0,0}',"""    local profile
    if arg.lua_mifa_target_tracy then
        assert(not soak and arg.lua_mifa_independent_movement=='yes' and ctx.expanded_spells and arg.lua_mifa_choice_wait=='yes')
        profile=require('mifa_target_tracy_check').new(ctx)
    end
    local balances={0,0,0,0}""")
lua=edit(lua,"        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)","""        if profile then pilot.done=profile.finished end
        require('mifa_expedition_check').survey(ctx,wait_and_sample,check,true,pilot)
        if profile then
            check('actual_target',profile.finished(),'real_earned=1')
            profile.mark_return()
            return
        end""")
lua=edit(lua,".start(ctx,'NATURAL',soak and 3000 or 950,function",".start(ctx,profile and 'TARGET_TRACY' or 'NATURAL',profile and 335 or soak and 3000 or 950,function")
lua=edit(lua,'            wait(120)\n            play_round','            wait(120)\n            if profile then profile.prepare(wait) end\n            play_round')
lua=edit(lua,"    end)\n    return function(kind,detail)","    end,profile~=nil)\n    return function(kind,detail)\n        if profile then profile.event(kind,detail) end")
lua=edit(lua,"if kind=='NATURAL_END' and stop_counters then","if (kind=='NATURAL_END' or kind=='TARGET_TRACY_END') and stop_counters then")
write('mifa_natural_party_check.lua',lua)
sup=get(EARLY/'run_check.py','6ae1279d74c6825e4749cdb8e46851de382c724c7267cc6af83647cf8b6b9240')
sup=sup.replace('early_tracy','target_tracy').replace('EARLY_TRACY_END','TARGET_TRACY_SAVED_END')
sup=edit(sup,"args.target_tracy='lua_mifa_target_tracy@yes' in observed","args.target_tracy=any(v in ('lua_mifa_target_tracy@3','lua_mifa_target_tracy@5','lua_mifa_target_tracy@7') for v in observed)")
sup=edit(sup,'    exit_deadline = None\n    # The editor',"""    exit_deadline = None
    target_trace_finished = None
    if getattr(args,'target_tracy',False):
        test_deadline = min(test_deadline,time.monotonic()+370)
    # The editor""")
sup=edit(sup,'        if heap:\n            heap.poll()',"""        if getattr(args,'target_tracy',False):
            marker=args.log_dir/'performance'/'target_tracy_complete.txt'
            if target_trace_finished is None and marker.exists():
                target_trace_finished=time.monotonic()
            if target_trace_finished is not None and time.monotonic()-target_trace_finished>25:
                print('Official target trace closed, waiting four native terminal markers timed out. Closing only the owned job.',flush=True)
                return False
        if heap:
            heap.poll()""")
write('run_check.py',sup)

side=get(EARLY/'capture_early.py','34e8ac067cb1935d0a53c210b90905c9595760292c3e4f23f3c6f139e0911b9d')
side=side.replace('early_tracy','target_tracy').replace('EARLY_TRACY','TARGET_TRACY').replace('P1早期公开Tracy','P1真实目标短窗')
side=edit(side,"'lua_mifa_target_tracy@yes' in opts","any(v in ('lua_mifa_target_tracy@3','lua_mifa_target_tracy@5','lua_mifa_target_tracy@7') for v in opts)")
side=edit(side,"if enabled and not proc and not disabled:","if enabled and not proc and not disabled and (room/'performance/target_tracy_trigger.txt').is_file():")
side=edit(side,"'-s','160'","'-s','16' if 'lua_mifa_target_tracy@5' in opts else '12'")
side=edit(side,'if disabled:break',"""if disabled and completed:
                    signal(room,'released')
                    break""")
side=edit(side,"        assert completed and disabled,'early diagnostic did not close normally'","""        if completed and not disabled:
            # An immediate P1 native exit may occur before the next live-loop poll.
            # The other seats wait for the confirmed close. Drain P1's own real log after its process ended.
            cutoff=time.perf_counter()+3
            while time.perf_counter()<cutoff:
                with log.open('rb') as tail:
                    for line in tail:
                        if b' event=TARGET_TRACY_PROFILE ' not in line:continue
                        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
                        assert r['run']==rid and r['seat']==r['client']=='1'
                        if r not in record['marks']:record['marks'].append(r)
                        if r['stage']=='disable_return' and r['pcall_ok']=='1' and r['value']!='false':disabled=True
                if disabled:
                    signal(room,'released')
                    break
                time.sleep(.05)
        assert completed and disabled,'target diagnostic did not close normally'""")
side=edit(side,"('armed','connected','complete')","('armed','connected','complete','trigger','released')")
side=edit(side,'time.perf_counter()+270','time.perf_counter()+335')
side=edit(side,'                time.sleep(.1)','                time.sleep(.015)')
write('capture_target.py',side)
checks={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.iterdir() if p.suffix in ('.lua','.py','.ps1')}
(HERE/'源清单.json').write_text(json.dumps(checks,indent=2),encoding='utf8')
