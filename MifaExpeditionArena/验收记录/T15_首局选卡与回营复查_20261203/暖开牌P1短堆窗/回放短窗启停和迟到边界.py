"""Replay the lifecycle through the real candidate controller with an inert heap provider."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

here=Path(__file__).resolve().parent
proj=next(p for p in here.parents if (p/'header.project').is_file())
sys.path[:0]=[str(here),str(proj/'playtest_assets')]
import party_warm_menu_heap as module
from warm_menu_trigger import MenuTrigger


def exercise(skip=False):
    name='1'*32
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp);clock=[100.0]
        p=object.__new__(module.PartyWarmMenuHeap)
        p.folder=root;p.run=name;p.trigger=MenuTrigger(name);p.stack=SimpleNamespace(__exit__=lambda *a:None)
        counts=[0,0]
        heap=SimpleNamespace(armed=False,active=False,meta={'creation_filetime':1},job=SimpleNamespace(root_pid=123))
        def start():
            counts[0]+=1;heap.active=True
            heap.meta.update(start_qpc_s=clock[0],enabled_qpc_s=clock[0]+.1,status='active')
        def stop(reason):
            counts[1]+=1;heap.active=False
            heap.meta.update(stop_requested_qpc_s=clock[0],stop_qpc_s=clock[0]+.1,status='stopped')
        heap.start=start;heap.finish=stop;heap.poll=lambda:None
        p.heap=heap;p.bind=lambda:None
        def record(seat,msg):
            p.marker(('[MIFA] client=%d round=3 mode=manual tick=100 '%seat+msg+' run='+name).encode())
        for s in (2,1):
            record(s,'event=XP_TEAM total=2014 xp=164 threshold=186 level=24')
            record(s,'event=NATURAL_POP counter_ns=100000000000 level=24 xp=2014')
            if s==2:assert p.trigger.due_s is None
        assert p.trigger.due_s==106
        with patch.object(module.time,'perf_counter',lambda:clock[0]):
            clock[0]=105.9;p.poll();assert counts==[0,0]
            if skip:record(1,'event=NATURAL_CARD_TRACE action=rebuild_begin token=3/r3.level25/r3.p1.q26 counter_ns=105000000000')
            clock[0]=106;p.poll();p.poll()
            if not skip:
                assert counts==[1,0] and json.loads((root/'party-boss-va-window.json').read_text())['pid']==123
                record(1,'event=NATURAL_CARD_TRACE action=rebuild_begin token=3/r3.level25/r3.p1.q26 counter_ns=112000000000')
                record(1,'event=NATURAL_CARD_TRACE action=request_begin token=3/r3.level25/r3.p1.q26 counter_ns=112600000000')
            clock[0]=121;p.poll();p.poll()
            p.__exit__(None,None,None)
        out=json.loads((root/'party-warm-menu-coverage.json').read_text())
        assert counts==([0,0] if skip else [1,1]) and out['full_menu_inside_trace']==(not skip)
        return dict(start_calls=counts[0],stop_calls=counts[1],covered=out['full_menu_inside_trace'])

if __name__=='__main__':
    out={'timely':exercise(),'already_open_before_due':exercise(True)}
    Path(sys.argv[1]).write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8')
    print(out)

