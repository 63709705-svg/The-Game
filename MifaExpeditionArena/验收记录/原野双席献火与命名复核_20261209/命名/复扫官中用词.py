"""检查官中名在策划正文、原野 UI、对象模板及本地化中的使用位置。"""
from collections import Counter
from itertools import chain
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PROJECT = ROOT/'MifaExpeditionArena'
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from qa018_game_text import iter_game_text
from verify_qa018_names import design_text


def main():
    data = json.loads((HERE/'参照_官方英简专名.json').read_bytes())
    terms = sorted({r['zh_cn'] for r in data['records']})
    docs = (r for r in design_text(ROOT/'秘法远征_策划资料包_20261028') if r['category']=='design_doc')
    game = (r for r in iter_game_text(PROJECT) if r['category'] not in {'lua_debug','lua_internal','eca_literal'})
    hits = []
    for row in chain(docs,game):
        for term in terms:
            if term in row['text']:
                pos = row['text'].index(term)
                hits.append({'词':term,'来源':row['source'],'位置':row['location'],'提取类别':row['category'],
                             '与整段完全相同':row['text']==term,'上下文':row['text'][max(0,pos-38):pos+len(term)+38]})
    print('逐位置字面命中',dict(Counter(r['词'] for r in hits)))
    result={'说明':'包含匹配可发现简称、引文和通用词。各词按其具体用途在命名核对报告中判读。引擎模板字段列入候选；来源字段和调试文本单独执行 QA_018。','命中':hits}
    (HERE/'中文用词复扫.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    docs_dir=ROOT/'秘法远征_策划资料包_20261028/策划正文'
    for edit in json.loads((HERE/'正式文案订正.json').read_bytes()):
        line=(ROOT/edit['来源']).read_text('utf-8-sig').splitlines()[edit['行号']-1]
        assert edit['现写法'] in line and edit['旧写法'] not in line
    assert '无尽模式' not in ''.join(p.read_text('utf-8-sig') for p in docs_dir.glob('*.md'))
    view=(PROJECT/'maps/EntryMap/script/mifa_meta_view.lua').read_text('utf-8-sig')
    assert "{'tasks','巡灯委托'}" in view and '委托进度' in view and "'任务'" not in view


if __name__=='__main__':
    main()
