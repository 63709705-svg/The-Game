"""Reconcile four archived K or L rounds using the same successful per-seat Present events."""
import argparse
import hashlib
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 复核坐标版四席 import analyze,compare,decode,read,save,study
from 复核飘字版四席 import summary


def ms(value):
    return '—' if value is None else f'{value:.4f}'


def verify(room):
    root=HERE.parent
    base={'J':root/'79f0af8cec194bdfa8c86f373baadc0c','G':root/'d0899f7c2233412db82149b098de70d2'}
    k='945eeafd288c4ea194c3a1e6347ccff3'
    l='41221381f1a2427881b1641e54fcbbf6'
    assert room.parent==root and room.name in (k,l)
    tag='K' if room.name==k else 'L'
    if tag=='L':
        base={'K':root/k,**base}
    primary=next(iter(base))
    archived=read(room/'原件指纹.json')
    assert archived['room']==room.name and archived['completed_normally']
    receipt=read(room/'supervised_gameplay_launch.json')
    latest=read(room/'运行版本.json')
    prior=read(base[primary]/'运行版本.json')
    def opts(values):return sorted(v for v in values if not v.startswith('lua_mifa_run@'))
    assert receipt['run']==room.name and opts(latest['arguments'])==opts(prior['arguments'])==opts(receipt['gameplay_options'])
    def sources(doc):return {v['path']:v['sha256'] for v in doc['source_files']}
    a,b=sources(prior),sources(latest)
    identical={p for p in a.keys()&b.keys() if a[p]==b[p]}
    assert 'maps/EntryMap/script/mifa_choice_view.lua' in identical
    frames=decode(room,room/'DXGI')
    print('verified native DXGI',frames,flush=True)
    doc=analyze(room,room,room/'DXGI')
    trace=study(room,frames,room/'DXGI')
    save(room/'选卡长帧取栈与内存原生对时.json',trace)
    comparisons={}
    before={}
    for label,path in base.items():
        before[label]=read(path/'逐局逐席原生帧时.json')
        item=compare(doc,trace,before[label],read(path/'选卡长帧取栈与内存原生对时.json'),room,path,label,tag)
        save(room/f'{label}与{tag}同卡真实窗口.json',item)
        comparisons[label]=item
    summary(room,comparisons[primary],before[primary],doc,False,tag,primary)
    differences=sorted((a.keys()&b.keys())-identical)
    changed=('共同记录的 '+str(len(a.keys()&b.keys()))+' 个源文件中，'
             +'、'.join(Path(p).name for p in differences)+' 的指纹有变化。') if differences else f'两房共同登记的 {len(identical)} 个源文件指纹全部相同。'
    if tag=='L':
        source='maps/EntryMap/script/mifa_meta_view.lua'
        assert source in b and source not in a
        old,new=[hashlib.sha256((root/'暖营界面短堆窗'/f'{v}实测营地界面.lua').read_bytes()).hexdigest() for v in ('K','L')]
        assert new==b[source] and old!=new
        changed+=f'L 另登记了营地界面；留存的 K/L 营地源码 SHA-256 分别为 `{old[:8]}…{old[-9:]}`、`{new[:8]}…{new[-9:]}`。'
        changed+='[K 营地源码](../暖营界面短堆窗/K实测营地界面.lua) · [L 营地源码](../暖营界面短堆窗/L实测营地界面.lua)'
    lines=['','## 同卡与源码核对','',
           f'{primary}、{tag} 两房启动参数逐项相同，正式卡面源码指纹相同。'+changed+
           f' [{primary} 运行版本](../'+base[primary].name+'/运行版本.json) · '+f'[{tag} 运行版本](运行版本.json)','',
           f'| 基线 | 局次 | 同席同批同牌同选项 | 完整 ≥150 ms 帧（基线 / {tag}） | 最大 ms（基线 / {tag}） |',
           '|---|---|---:|---:|---:|']
    for label,item in comparisons.items():
        for period,name in [('first','首局'),('later','后续局')]:
            group=item['exact_pairs'][period]
            old,new=group[label.lower()],group[tag.lower()]
            lines.append(f"| [{label} / {tag}]({label}与{tag}同卡真实窗口.json) | {name} | {group['pairs']} | "
                         f"{old['whole_slow']} / {new['whole_slow']} | {ms(old['whole_max'])} / {ms(new['whole_max'])} |")
    lines.extend(['',f'| 冷启动后首个真实窗口 | {primary} / {tag} 完整最大 ms | {tag} 首批次及点击 |','|---|---:|---|'])
    for seat in '1234':
        first=[min((w for w in d['cycles'][0]['local_windows'] if w['seat']==seat and not w['diagnostic_overlap']),key=lambda w:w['begin']) for d in (before[primary],doc)]
        j,k=first
        lines.append(f"| P{seat} | {ms(j['max_ms'])} / {ms(k['max_ms'])} | {k['batch']} · {k['picked']} |")
    lines.extend(['','| 历史首局慢窗对应奖励 | 所见牌和实际点击 | 最长完整帧 ms |',
                  '|---|---|---:|'])
    for seat,batch in ([('2','r1.level17'),('1','r1.level19'),('2','r1.level19')] if tag=='L' else [('2','r1.level17')]):
        for label in (['J','K','L'] if tag=='L' else ['J','K']):
            d=doc if label==tag else before[label]
            target=[w for w in d['cycles'][0]['local_windows'] if w['seat']==seat and w['batch']==batch and not w['diagnostic_overlap']]
            for w in target:
                lines.append(f"| {label} P{seat} {batch} | {', '.join(w['cards'])} · {w['picked']} | {ms(w['max_ms'])} |")
            if not target:
                lines.append(f'| {label} P{seat} {batch} | 无已验收的本席窗口 | — |')
    with (room/'首局与暖局选卡.md').open('a',encoding='utf8') as fp:
        fp.write('\n'.join(lines)+'\n')
    print([[label,item['exact_pairs']['first']['pairs'],item['exact_pairs']['first'][tag.lower()]['whole_slow']] for label,item in comparisons.items()])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    verify(parser.parse_args().archive.resolve())
