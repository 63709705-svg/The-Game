from pathlib import Path
import re,collections,hashlib,json
d=Path(__file__).resolve().parent
room=d.parents[1]/'T14-05_T16-05_同拍救援与夜孢_20261208/策划/双席结算原图'
traces=[];files={}
for p in sorted(room.glob('lua_player*.log')):
 raw=p.read_bytes();files[p.name]=hashlib.sha256(raw).hexdigest();trace=[]
 for s in raw.decode('utf-8',errors='replace').splitlines():
  if 'event=CHOICE_RNG ' not in s and 'event=CHOICE_POOL ' not in s:continue
  fields=dict(re.findall(r'(\w+)=([^\s]+)',s.partition('[MIFA] ')[2]))
  fields.pop('client');trace.append(fields)
 traces.append(trace)
assert len(traces)==2 and traces[0]==traces[1]
rng=[r for r in traces[0] if r['event']=='CHOICE_RNG']
pools=[r for r in traces[0] if r['event']=='CHOICE_POOL']
assert [int(r['seq']) for r in rng]==list(range(1,157)) and len(pools)==16
j={'run':rng[0]['run'],'same_ordered_rows':len(traces[0]),'source_sha256':files,'draws':156,'pools':16,
   'pool_versions':sorted({r['catalog'] for r in pools}),'seeds_in_native_log':sorted({r['seed'] for r in rng}),
   'instance_hash':hashlib.sha256(json.dumps(traces[0],sort_keys=True).encode()).hexdigest(),
   'limits':'本房为两席多批铭物发牌，仅确认实际消费同一引擎随机流。固定种子的跨同房重复、普通升级重抽/排除仍待专房。'}
(d/'双席抽取序列旁证.json').write_text(json.dumps(j,ensure_ascii=False,indent=2),encoding='utf8')
print(j)
