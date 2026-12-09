"""Build the offline blinded player. Keep the source index separate from the participant file."""
from pathlib import Path
from hashlib import sha256
import base64
import io
import json
import wave

here=Path(__file__).resolve().parent
audit=here.parents[1]
combined=next(audit.glob('T14-05_T16-05*/四席救援/声音/74ed*/原声节选'))
two=next(audit.glob('T14-05_三阶段*/声音/b2b9*/原声节选'))
solo=next(audit.glob('T14-05_开救*/四席声音/6a6*/原声节选'))
track=next(audit.glob('T14-05_二阶段*/四席声音/4d5e*/原声节选'))
items=[(combined/f'P{n}_同拍原混音.wav',7,0) for n in range(1,5)]+[
    (two/'P1_同拍原混音.wav',6,0),(two/'P4_同拍原混音.wav',6,0),
    (solo/'P2_r1_救援开始.wav',1,0),(solo/'P3_r1_救援开始.wav',1,0),
    (solo/'P1_r1_首轮齐射.wav',2,0),(track/'P4_二阶段首次追踪.wav',4,0),
    (combined/'P3_暂停.wav',0,.45),(combined/'P2_回营.wav',0,.4)]
version='MIFA-T14-LISTEN-20261209-A'
hash_bytes=lambda b:sha256(b).hexdigest()
records=[];sources=[]
for path,mask,start_s in items:
    source=path.read_bytes()
    with wave.open(io.BytesIO(source)) as f:
        assert (f.getnchannels(),f.getsampwidth(),f.getframerate())==(2,2,44100)
        offset=round(start_s*44100); length=round(2.4*44100)
        assert f.getnframes()>=offset+length
        f.setpos(offset);pcm=f.readframes(length)
    target=io.BytesIO()
    with wave.open(target,'wb') as out:
        out.setparams((2,2,44100,0,'NONE','not compressed'));out.writeframes(pcm)
    wav=target.getvalue()
    id=hash_bytes(wav)[:16]
    answer=hash_bytes(f'{version}|{id}|{mask}'.encode())
    records.append({'id':id,'answer':answer,'audio':base64.b64encode(wav).decode()})
    sources.append(dict(id=id,source=str(path.relative_to(audit).as_posix()),source_sha256=hash_bytes(source),start_sample=offset,
                        length=length,pcm_sha256=hash_bytes(pcm),answer_mask=mask,commitment=answer))
assert len(set(r['id'] for r in records))==12
records.sort(key=lambda r:r['id']);sources.sort(key=lambda r:r['id'])
html=(here/'播放器模板.html.in').read_text(encoding='utf8').replace('/*__SAMPLES__*/null',json.dumps(records,separators=(',',':'))).replace('@VERSION@',version)
(here/'四席提示音盲听.html').write_text(html,encoding='utf8')
(here/'制作核对_来源与答案.json').write_text(json.dumps({'version':version,'choice_bits':{'开救':1,'齐射':2,'追踪':4},'samples':sources},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('12 unique anonymous stereo PCM files, 105840 frames each; quiz bytes',len(html.encode('utf8')))

