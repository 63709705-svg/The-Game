"""Check the selected seat and supervisor against known historical data and native exit sequences."""
from pathlib import Path
from types import SimpleNamespace
import json
import runpy
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from p3_frame_helpers import add_early_frames

RID = '48585a8020f74d90a474423dfb8f61b6'
ROOM = HERE.parents[4]/'maps/EntryMap/script/.log'/RID
OUT = HERE.parents[2]/RID
load = lambda path: json.loads(path.read_text('utf8'))


def native_replay():
    source = load(OUT/'实卡与原生帧.json')
    menu, = [m for m in source['all_menus'] if m['seat']=='3' and m['batch']=='r1.level5']
    fit = {'anchors':[{'q':round(v*1e9)} for v in menu['own_range']]}
    available = add_early_frames(ROOM, source, OUT/'DXGI/dxgi_frames.csv', fit)
    selected = [f for f in available.values() if f['seat']=='3' and f.get('included_early_phase')=='selectable']
    frame, = selected
    assert abs(frame['ms']-913.2557)<0.0001 and len(frame['confirmed_samples']) == 2
    return {'p3_ms':frame['ms'],'sample_pairs':len(frame['confirmed_samples'])}


def exit_replay(final_code=None):
    supervise = runpy.run_path(str(HERE/'run_check.py'))['supervise']
    elapsed = 0.0
    def advance(seconds):
        nonlocal elapsed
        elapsed += seconds
    def codes():
        return {1:0,2:0,3:259 if elapsed<2 or final_code is None else final_code,4:0}
    def poll(folder,event,positions,results,*rest):
        assert event==b'TARGET_TRACY_SAVED_END'
        results.update(dict.fromkeys([1,2,3,4],True))
    state = SimpleNamespace(check_owner=None,log_dir=ROOM,players=4,suite='naturalparty',target_tracy=True)
    time = SimpleNamespace(monotonic=lambda:elapsed,sleep=advance)
    with patch.dict(supervise.__globals__,time=time,captures=lambda args:[],poll_logs=poll):
        verdict=supervise(SimpleNamespace(active_process_count=4),state,SimpleNamespace(process_codes=codes))
    assert verdict is (final_code==0)
    assert elapsed>=2 and (elapsed<3 if final_code is not None else elapsed>45)
    return {'final_p3_code':final_code,'verdict':verdict,'simulated_wait_s':round(elapsed,1)}


if __name__=='__main__':
    result={'historical_p3':native_replay(),'supervisor_replays':[exit_replay(v) for v in (0,1,None)]}
    print(json.dumps(result,ensure_ascii=False))
