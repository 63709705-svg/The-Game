"""从首版范围原文和当前工作簿逐项重算，无需启动 Excel。"""
from collections import Counter
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BOOK = ROOT / 'outputs/01a20bfd-cd87-74f0-9c55-d18f473f017d/秘法远征_分步制作计划.xlsx'
PLAN = ROOT / '秘法远征_策划资料包_20261028/策划正文/15_Y3核心玩法制作顺序.md'
PREVIOUS = HERE.parents[1] / '原野双席弹体互毁与余名复核_20261209/策划/完成度逐项复算.json'
SHEETS = ('术式与构筑','角色与成长','地图敌人与首领','界面与文案','系统与验收','美术需求','外观取舍')


def rows(z, index, strings):
    sheet = ET.fromstring(z.read(f'xl/worksheets/sheet{index}.xml'))
    for source in sheet.findall('.//{*}sheetData/{*}row'):
        if int(source.get('r')) < 6:
            continue
        row = {}
        for cell in source.findall('{*}c'):
            key = re.sub(r'\d+', '', cell.get('r'))
            val = cell.findtext('{*}v', '')
            if cell.get('t') == 's':
                val = strings[int(val)]
            elif cell.get('t') == 'inlineStr':
                val = ''.join(cell.find('{*}is').itertext())
            row[key] = val
        yield row


def count(states, done):
    accepted, total = states.count(done), len(states)
    return {'验收': accepted, '总数': total, '百分比': f'{accepted / total:.1%}'}


def detail_progress(counts):
    accepted, excluded, total = counts['已验收'], counts['已核准不采用'], sum(counts.values())
    closed = accepted + excluded
    return {'已验收': accepted, '核准不采用': excluded, '有据关闭': closed, '待关闭': total - closed,
            '总数': total, '验收百分比': f'{accepted / total:.1%}', '关闭百分比': f'{closed / total:.1%}'}


if __name__ == '__main__':
    original = PLAN.read_text('utf-8').split('## 第一版做到什么程度', 1)[1].split('## 制作总顺序', 1)[0]
    id_pattern = r'(?:CH|SP|EN|MP|EV|OB|AU|EL|RX|BS)_\d+|UI_(?:HUD|CHOICE|RESULT|LOBBY)'
    ids = set(re.findall(id_pattern, original))
    assert len(ids) == 20
    with ZipFile(BOOK) as z:
        strings = [''.join(s.itertext()) for s in ET.fromstring(z.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in z.namelist() else []
        planned = [r for r in rows(z,5,strings) if r.get('B','').isdigit() and r.get('D') in ('已完成','未完成')]
        core, assets, detail = {}, {}, []
        for index,name in enumerate(SHEETS,9):
            for r in rows(z,index,strings):
                if not r.get('A') or not r.get('D'): continue
                stable_id, status = r['A'],r['D']
                detail.append(status)
                if stable_id in ids and index < 14:
                    assert stable_id not in core
                    core[stable_id] = {'名称':r['C'],'状态':status,'表':name,'原表已做':r.get('E',''),'原表待补':r.get('F','')}
                if index==14 and stable_id.removeprefix('REQ_') in ids:
                    assets[stable_id] = status
        assert len(core)==len(assets)==20
        assert len(planned)==140 and len(detail)==1208
        result={'原表':BOOK.relative_to(ROOT).as_posix(),'首版范围':PLAN.relative_to(ROOT).as_posix(),
                '试玩步骤1至15':count([r['D'] for r in planned if int(r['B'])<16],'已完成'),
                '历史全计划':count([r['D'] for r in planned],'已完成'),
                '首版具名':count([s['状态'] for s in core.values()],'已验收'),
                '首版正式美术':count(list(assets.values()),'已验收'),
                '七表原始计数':dict(Counter(detail)),
                '首版待完整验收':[k for k,v in core.items() if v['状态']!='已验收'],'首版逐条':core}
    previous = json.loads(PREVIOUS.read_text('utf-8'))
    result['七表前后对照'] = {'前次原件': PREVIOUS.relative_to(ROOT).as_posix(),
                           '前次': detail_progress(previous['七表原始计数']),
                           '本次': detail_progress(result['七表原始计数'])}
    result['首版前后对照'] = {
        '前次': previous['首版具名'],
        '本次': result['首版具名'],
        '状态变动': [{'编号': key, '名称': row['名称'], '原状态': previous['首版逐条'][key]['状态'], '现状态': row['状态']}
                 for key, row in core.items() if previous['首版逐条'][key]['状态'] != row['状态']],
    }
    (HERE/'完成度逐项复算.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(result['试玩步骤1至15'],result['历史全计划'],result['首版具名'],result['首版正式美术'],result['七表原始计数'])
