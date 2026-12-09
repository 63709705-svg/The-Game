"""Preserve the two incomplete control runs and the exact reason each stopped."""
import hashlib
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
read=runpy.run_path(str(HERE/'双端原始日志复算.py'))['raw']
samples=[('自然钟','93804fa05e1644a2b7a1682681a4690b','boundary_hit_and_reset'),
         ('近窗截止拍与齐射中段','f1671c38ec8844129cad7a823c4fc2e8','unharmed_at_old_expiry')]
for group,run,failed in samples:
    room=HERE/group/run
    views=[]
    for seat in (1,2):
        path,=room.glob(f'lua_player{seat:02d}*.log')
        records=read(path,run,seat)
        def find(event,**kv):
            return [r for r in records if r['event']==event and all(r.get(k)==str(v) for k,v in kv.items())]
        def one(event,**kv):
            matches=find(event,**kv)
            assert len(matches)==1,(seat,event,kv,len(matches))
            return matches[0]
        def keep(r,names):
            return {k:r[k] for k in names.split()}
        case=one('HANDOFF_CASE',name=failed,**{'pass':0})
        roles=one('HANDOFF_CASE',name='distinct_locks')
        ends=[one('SPIT_END',tick=9600,key=roles[k]) for k in ('a','b')]
        assert len(find('XP_TEAM',tick=9600))==4 and one('BOSS_FIELD_CLEARED',tick=9600)['pending']=='2'
        out={'session':one('READY')['session'],'failed_case':case['name'],
             'no_seek':not find('HANDOFF_SEEK'),'shots':[keep(r,'tick key reason hit x y') for r in ends],
             'xp_arrivals':len(find('XP_TEAM',tick=9600)), 'queued_seats':one('CHOICE_OPEN',tick=9600)['seats']}
        if group=='自然钟':
            assert [r['reason'] for r in ends]==['reset','reset'] and not find('DAMAGE_APPLIED',key=roles['a'])
            assert [int(r['tick']) for r in find('HANDOFF_CLOCK')]==list(range(1000,9001,1000))
            out['shooting_distance_logged_cm']=one('SPIT_WARN',key=roles['a'])['distance']
        else:
            assert [r['reason'] for r in ends]==['hit','reset']
            h=one('DAMAGE_APPLIED',tick=9600,key=roles['a'])
            potion=one('POTION_PICKUP',tick=9600,player=1)
            assert float(h['hp_loss'])==float(potion['restored'])==8
            out['explicit_damage']=keep(h,'tick key source target hp_before hp_after hp_loss')
            out['potion']=keep(potion,'tick id player before after restored')
            out['expiry_after_real_heal']=keep(one('HANDOFF_FIELD',tick=9647),'tick hp1 hp2')
        views.append(out)
    assert views[0]==views[1]
    assert json.loads((room/'cleanup.json').read_bytes())['remaining']==0
    data={'run':run,'clients_agree':True,'completed':False,'native':views[0],
          'sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in room.iterdir() if p.is_file() and p.suffix in {'.png','.log'}}}
    (room/'对照诊断.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')

