"""Match measured MicroSE sample allocations to project audio keys, on-disk Vorbis streams and game receipts."""
from bisect import bisect_right
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import struct

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'playtest_assets/feedback_audio/manifest.json').is_file())
pack=project/'playtest_assets/feedback_audio'
manifest=json.loads((pack/'manifest.json').read_text(encoding='utf-8-sig'))['objects']
room=next(p for p in here.iterdir() if (p/'performance/solo-heap.json').is_file())
receipt=json.loads((room/'performance/solo-heap.json').read_text(encoding='utf-8-sig'))
assets=[]
for key,meta in manifest.items():
    path=pack/meta['file']
    data=path.read_bytes()
    pos=0
    stream=None
    pages=0
    while pos<len(data):
        assert data[pos:pos+5]==b'OggS\0'
        flag,granule,serial,number=struct.unpack_from('<BQII',data,pos+5)
        assert number==pages and (stream is None or stream==serial)
        stream=serial
        segments=data[pos+26]
        payload=pos+27+segments
        if pages==0:
            assert flag&2 and data[payload:payload+7]==b'\x01vorbis'
            channels,hz=struct.unpack_from('<BI',data,payload+11)
        pos=payload+sum(data[pos+27:payload])
        pages+=1
    assert pos==len(data) and flag&4 and granule>0 and channels>0
    assets.append(dict(key=key,cue=meta['cue'],file=meta['file'],ogg_sha256=hashlib.sha256(data).hexdigest(),
        pages=pages,channels=channels,hz=hz,decoded_frames=granule,pcm16_B=granule*channels*2))
sec=lambda tag:datetime.strptime(tag,'%m-%d %H:%M:%S.%f').replace(year=2026).timestamp()
clock=[];plays=[]
with next(room.glob('lua_player01_*.log')).open(encoding='utf-8-sig') as f:
    for i,line in enumerate(f):
        if '[MIFA]' not in line:continue
        fields=dict(re.findall(r'(\w+)=([^\s]+)',line))
        if fields.get('run')!=room.name:continue
        if fields.get('event') not in ('FEEDBACK_AUDIO','SOAK30_SAMPLE','SOAK30_CYCLE_END','CAMP_MEMORY_BEGIN','CAMP_MEMORY_END'):continue
        wall=sec(line[1:line.index(']')])
        if 'counter_ns' in fields:
            clock.append((i,int(fields['counter_ns'])/1e9,wall))
        if fields['event']=='FEEDBACK_AUDIO' and fields.get('native')=='1':
            plays.append((i,wall,fields))
indices=[v[0] for v in clock]
matches=[]
with (here/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig') as f:
    for row in csv.DictReader(f):
        if row['kind']!='heap_expand_game_stack_3':continue
        tick=int(row['qpc'])/receipt['qpc_frequency_hz']
        candidates=[a for a in assets if a['pcm16_B']==int(row['size_B'])]
        nearby=[]
        for i,wall,fields in plays:
            k=bisect_right(indices,i)
            if not 0<k<len(clock):continue
            a,b=clock[k-1:k+1]
            if tick<a[1]-1.25 or tick>b[1]+1.25:continue
            # Use both neighboring native QPC anchors. Log wall-time interpolation has frame-level precision.
            estimates=[z[1]+wall-z[2] for z in (a,b)]
            nearby.append(dict(tick=fields['tick'],cue=fields['kind'],sound=fields['sound'],token=fields.get('token'),
                prior_qpc=a[1],next_qpc=b[1],request_minus_estimated_play_ms=[round(1000*(tick-e),3) for e in estimates]))
        matches.append(dict(qpc=row['qpc'],size_B=int(row['size_B']),status_at_trace_end=row['end_kind'],
            unique_asset_in_pack=len(candidates)==1,asset_keys=[a['key'] for a in candidates],nearby_native_audio=nearby))
doc=dict(room=room.name,pid=receipt['pid'],assets=assets,matches=matches)
(here/'两笔MicroSE缓冲与项目音频帧数.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for m in matches:
    print(m['size_B'],m['asset_keys'],[(x['cue'],x['request_minus_estimated_play_ms']) for x in m['nearby_native_audio'] if x['sound'] in m['asset_keys']])
