"""Bounded heap trace for the real settlement-to-camp transition on the supervisor's own process."""
import re
from solo_heap_trace import BoundHeap

class ReturnHeap(BoundHeap):
    def marker(self,line):
        if b' event=CAMP_BINDINGS ' not in line:return
        v=dict(re.findall(rb'(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[-1]))
        if v.get(b'run')!=self.run.encode() or v.get(b'client')!=b'1':return
        stage=v[b'stage'].decode()
        qpc=int(v[b'counter_ns'])/1e9
        if stage=='heap_begin' and v.get(b'round')==b'1' and not self.armed:
            self.armed=True
            self.meta.update(selected='single real return from settled defeat to ready camp',native_before_qpc_s=qpc)
            try:self.start()
            except Exception as error:
                self.meta['error']=str(error)
                self.meta['status']='start_failed'
                self.finish('start_error')
        if stage in ('result_snapshot','returned','stable') and self.armed:
            self.snapshot_unit_regions(stage,qpc,prefix='return-regions-')
