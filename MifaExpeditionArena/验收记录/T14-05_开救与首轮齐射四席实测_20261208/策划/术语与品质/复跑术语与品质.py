"""Read the live choice widgets while reusing archived gameplay flows; verify ordinary and special reward distributions."""
from pathlib import Path
import json, sys, subprocess, re, hashlib
from collections import Counter
HERE = Path(__file__).resolve().parent
P = next(x for x in HERE.parents if (x/'header.project').exists())
A = P/'验收记录'
sys.path.insert(0, str(P/'playtest_assets'))
from qa018_game_text import iter_game_text
from verify_common_upgrades import verify
from verify_piercing import read_native_rows
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def execute(suite, external=None):
    runner=A/'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    cmd=[sys.executable,'-X','utf8',str(runner),str(P),suite,sys.argv[1]]
    if external: cmd+=['--external',str(external)]
    r=subprocess.run(cmd,cwd=P,capture_output=True,encoding='utf8',errors='replace')
    if r.returncode: raise RuntimeError(r.stdout+r.stderr)
    return r.stdout.splitlines()
def save(name, data): (HERE/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def main():
    controls=execute('term_checks',HERE/'术语控件复核.lua')
    profile=execute('profile_labels',HERE/'研习六项复核.lua')
    grades=execute('grade_checks',HERE/'品质逐档复核.lua')
    suites={x:execute(x) for x in ['test_common_upgrade_pool_offline','test_periodic_omen_offline','test_saved_luck_offline']}
    native=next((A/'十种通用升级卡_20261203/原生实测').glob('749bdd*'))
    original=verify(native)
    assert len(original['cards'])==10
    native_logs=[{'file':str(x.relative_to(P)),'sha256':sha(x)} for x in native.glob('lua_player*.log')]
    save('品质核对.json',dict(boundaries=grades,production_regressions=suites,original_room=native.name,native_logs=native_logs,native_card_checks=original))
    terms=['巡灯者','术式','调律','刻印','研习']
    rules={t:re.compile(x,re.I) for t,x in zip(terms,[r'巫师|法师|Wizard(?:s)?(?:\b|$)',r'法术|魔法技能|战斗技能|\bspells?\b',r'注魔|元素注入|\binfusions?\b',r'行为改造|增强符文|\baugmentations?\b',r'附魔|\benchantments?\b'])}
    rows=[]
    candidates=[]
    candidate_categories=Counter()
    cats=Counter()
    for r in iter_game_text(P):
        cats[r['category']]+=1
        if not r['source'].startswith(('maps/EntryMap/script/mifa','campinfo.json')):continue
        if any(t in r['text'] for t in terms):rows.append({k:r[k] for k in ['source','location','text','category']})
        for t,pattern in rules.items():
            if pattern.search(r['text']):
                candidates.append((t,r['source'],r['location'],r['text']))
                candidate_categories[r['category']]+=1
                assert not re.search('巫师|法师|魔法技能|战斗技能|法术|注魔|元素注入|行为改造|增强符文|附魔',r['text']),r
                if r['category'] in ('lua_ui','native_ui'):
                    assert r['text']=='infusion.title',r
    assert all(any(t in r['text'] for r in rows) for t in terms)
    checks={t:bool(rule.search(alias)) for (t,rule),alias in zip(rules.items(),['Wizard','魔法技能','元素注入','行为改造','附魔'])}
    assert all(checks.values())
    save('玩家称谓与控件.json',dict(choice=controls,camp_and_results=profile,source_counts=cats,active_display_uses=rows,raw_alias_candidates=candidates,alias_categories=candidate_categories,positive_controls=checks))
    print('native cards',len(original['cards']),'sources',sum(cats.values()),'usages',len(rows),'alias candidates',len(candidates))
    verify_paired_grades()
    print('candidate categories',candidate_categories)


def verify_paired_grades():
    cases=[('多人通用卡隔离与精进_20261203/2人/f3c28492008349f69e022525c8c4dc08','3','r1.level12','UG_011',18),('定期奇遇_20261206/双端重抽与重发/9eb2d9e8c80c477a948176c9743d288e','4','r1.level9','UG_010',50)]
    pairs=[]
    for rel,tier,batch,option,delta in cases:
        root=A/rel
        per_client=[]
        for log in sorted(root.glob('lua_player*.log')):
            stream=read_native_rows(log,root.name)
            accept=[e for e in stream if e['event']=='CHOICE_APPLIED' and e.get('tier')==tier and e.get('player')=='1' and e.get('batch')==batch and e.get('option')==option and e['origin']=='ui']
            assert len(accept)==1 and float(accept[0]['delta'])==delta, (rel,log,accept)
            assert any(e['event']=='CHOICE_INPUT_SYNC' and e.get('batch')==batch and e.get('option')==option and e.get('accepted')=='1' for e in stream)
            per_client.append(dict(log=log.name,sha256=sha(log),receipt={k:v for k,v in accept[0].items() if k not in ('client','mode','run')}))
        assert len(per_client)==2 and per_client[0]['receipt']==per_client[1]['receipt']
        pairs.append(dict(room=rel,clients=per_client))
    save('秘藏与圣遗双端原件.json',pairs)


if __name__=='__main__':
    main()
