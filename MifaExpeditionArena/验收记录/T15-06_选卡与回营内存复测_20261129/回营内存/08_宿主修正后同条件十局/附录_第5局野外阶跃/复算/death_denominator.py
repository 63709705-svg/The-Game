from pathlib import Path
import sys,re,json,math,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import source
for guid,limit in [('521d7007e7ea4ac1839f704728271422',10),('1f9492ffb41f4697b1bdc22b1060ed8d',10),('e18454431d8840a6b1b5009453890b49',5)]:
    if '--full-latest' in sys.argv: limit=10
    pending={};c=collections.defaultdict(collections.Counter)
    for raw in next(source(guid).glob('lua_player01_*.log')).open('rb'):
        if b' event=UNIT_DIED ' not in raw and b' event=XP_ORB_DROP ' not in raw:continue
        kv={k.decode():v.decode() for k,v in re.findall(rb'(\w+)=([^\s]+)',raw)}
        rnd=int(kv['round'])
        if rnd>limit:break
        if kv['event']=='UNIT_DIED':
            pending[rnd,kv['target']]=kv;continue
        if kv['kind'] not in ('EN_001','EN_005'):continue
        hit=pending.pop((rnd,kv['source']),None)
        if not hit:continue
        case=hit['key']=='native' and hit['source']=='0' and hit['hits']=='0'
        length=math.hypot(float(kv['death_x'])+3398.4249115,float(kv['death_y'])-2403.240395)
        for group in (0,rnd):
            c[group][case,'all']+=1
            if length<=1000:c[group][case,'close']+=1
    print(guid,{r:{str(sample):[q[sample,'close'],q[sample,'all']] for sample in (True,False)} for r,q in sorted(c.items()) if r==0 or q[True,'all']>0})

