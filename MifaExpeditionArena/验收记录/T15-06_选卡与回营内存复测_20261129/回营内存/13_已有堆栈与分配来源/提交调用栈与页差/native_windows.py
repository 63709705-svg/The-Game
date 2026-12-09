"""Use original native QPC receipts to describe either short fixture or ordinary field work."""
import re


def windows(log,meta,etw):
    hz=meta['qpc_frequency_hz']
    if not meta['selected'].startswith('round 1 first field sample'):
        return etw.native_intervals(log,meta['run'],hz)
    samples=[]
    with log.open('rb') as f:
        for line in f:
            if b' event=SOAK30_SAMPLE ' not in line:continue
            fields=dict(re.findall(rb"(\w+)=([^\s]+)",line.split(b'[MIFA] ',1)[-1]))
            assert fields[b'run'].decode()==meta['run'] and fields[b'client']==b'1'
            qpc=(int(fields[b'counter_ns'])*hz+500_000_000)//1_000_000_000
            phase='round'+fields[b'round'].decode()+'_'+fields[b'phase'].decode()
            samples.append((qpc,phase))
    assert len(samples)>2 and all(a[0]<b[0] for a,b in zip(samples,samples[1:]))
    spans=[]
    for (start,phase),(end,_) in zip(samples,samples[1:]):
        if spans and spans[-1][2]==phase:
            spans[-1]=(spans[-1][0],end,phase)
        else:
            spans.append((start,end,phase))
    return spans
