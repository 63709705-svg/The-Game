"""Compare native client combat streams in source order, excluding only local seat and timestamps."""
from pathlib import Path
from collections import Counter
import hashlib,json,re
here=Path(__file__).resolve().parent
project=here.parents[3]
archive=project/'验收记录'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
first=load(next(archive.rglob('双端原件与当前战斗复跑.json')))
second=load(next(archive.rglob('原房回执与当前规则.json')))
sources={k:(project/v['native_room'],list(v['native_logs_sha256'])) for k,v in first['spells'].items()}
lookup={'SP_003':'orb_feedback','SP_007':'areas','SP_009':'hexbomb','SP_010':'familiar','SP_013':'areas','SP_014':'phantom','SP_015':'rockyroad','SP_018':'lampfield','SP_022':'vine','SP_025':'buzzsaw'}
for k,n in lookup.items():
 v=second['native'][n];sources[k]=(project/v['room'],list(v['log_sha256']))
for i,tag in [(1,'aaa2e75cf39f416d88120efef05ac259'),(2,'e031638df7274bda975ca7b2954b46fa')]:
 folder=next(archive.rglob(tag));sources[f'SP_{i:03}']=(folder,[p.name for p in sorted(folder.glob('lua_player*.log'))])
assert len(sources)==25
out={}
for spell,(folder,files) in sorted(sources.items()):
 streams=[];hashes={}
 for name in files:
  p=folder/name;raw=p.read_bytes();hashes[name]=hashlib.sha256(raw).hexdigest();rows=[]
  for ln in raw.decode('utf8',errors='replace').splitlines():
   if 'spell='+spell not in ln or '[MIFA]' not in ln: continue
   s=ln.partition('[MIFA] ')[2];f=dict(re.findall(r'(\w+)=([^\s]+)',s))
   if f.get('spell')!=spell:continue
   ev=f['event']
   if not(ev in ('HIT_RESOLVED','DAMAGE_APPLIED','ORB_SPLIT','CAST_COMMITTED','AREA_CAST','AREA_PULSE') or ('LOCK' in ev and ev not in ('TRAINING_LOCK','BOSS_LOCK')) or ev.endswith('_TARGET')):continue
   # Use every combat field including requested/actual target, wire key, tick, damage and split generation.
   rows.append({k:v for k,v in f.items() if k not in ('client',)})
  streams.append(rows)
 assert len(streams)>=2 and all(x==streams[0] for x in streams[1:]),(spell,folder,[len(x) for x in streams])
 rows=streams[0];counts=Counter(r['event'] for r in rows)
 hits=[r for r in rows if r['event']=='DAMAGE_APPLIED'];assert hits,spell
 uniq={(r['round'],r['run'],r['key']) for r in hits};assert len(uniq)==len(hits),(spell,len(uniq),len(hits))
 out[spell]={'room':folder.relative_to(project).as_posix(),'seats':len(files),'logs_sha256':hashes,'identical_ordered_rows':len(rows),'event_counts':counts,'first_hits':[{k:r[k] for k in ['tick','cast','source','target','key','actual']} for r in hits[:4]],'identical_stream_sha256':hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()}
(here/'25术原生多席目标次序.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print(len(out),'spells,',len({e['room'] for e in out.values()}),'rooms,',sum(e['identical_ordered_rows'] for e in out.values()),'identical rows,',sum(e['event_counts']['DAMAGE_APPLIED'] for e in out.values()),'unique per-spell native damage receipts.')
