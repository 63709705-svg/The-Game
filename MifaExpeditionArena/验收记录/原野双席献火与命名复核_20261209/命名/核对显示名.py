"""从命名登记、制作计划和本轮英简参照重新核对完整显示名。"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import posixpath
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PACK = ROOT / '秘法远征_策划资料包_20261028'
DATA = PACK / '数据'
XLSX = ROOT / 'outputs/01a20bfd-cd87-74f0-9c55-d18f473f017d/秘法远征_分步制作计划.xlsx'
X = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def read(path):
    return json.loads(path.read_bytes())


def key(name):
    return ''.join(c for c in unicodedata.normalize('NFKC', name or '').casefold() if c.isalnum())


def english_forms(name):
    if not name:
        return set()
    parts = {name, *name.split(' / ')}
    if ',' in name:
        parts.add(name.split(',', 1)[0])
    return {key(part) for part in parts if key(part)}


def workbook_rows(path, selected, first_row):
    with ZipFile(path) as book:
        shared = [''.join(v.itertext()) for v in ET.fromstring(book.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in book.namelist() else []
        rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))}
        for sheet in ET.fromstring(book.read('xl/workbook.xml')).findall(f'.//{X}sheet'):
            title = sheet.get('name')
            if title not in selected:
                continue
            dest = rels[sheet.get(R+'id')]
            part = dest.lstrip('/') if dest.startswith('/') else posixpath.normpath(posixpath.join('xl',dest))
            for row in ET.fromstring(book.read(part)).iter(X+'row'):
                number = int(row.get('r'))
                if number < first_row:
                    continue
                cols = {}
                for c in row.iter(X+'c'):
                    col = re.sub(r'\d+', '', c.get('r'))
                    if col not in ('A','B','C','D','E'):
                        continue
                    value = c.findtext(X+'v', '')
                    if c.get('t') == 's':
                        value = shared[int(value)]
                    elif c.get('t') == 'inlineStr':
                        value = ''.join(c.find(X+'is').itertext())
                    cols[col] = value
                if cols.get('A'):
                    yield title, number, cols


def audit():
    entries = {}
    for filename in ('name_index','art_name_extensions'):
        for source in read(DATA/(filename+'.json'))['records']:
            identity = source['id']
            assert identity not in entries and source['new_name'].strip()
            entries[identity] = {'项目名':source['new_name'], '登记来源': filename, '类别':source.get('kind') or source['reference_type'],
                                 '参考原名': source.get('source_name'), '工作簿位置':[]}
    # The 12 named pages have their own design table and art requirement IDs.
    pagefile = PACK/'策划正文/07_界面交互与设置.md'
    pages = re.findall(r'^\| (UI_[A-Z_]+) \| ([^|]+?) \|', pagefile.read_text('utf-8-sig'), re.M)
    for identity, name in pages:
        entries[identity] = {'项目名':name,'登记来源':pagefile.name,'类别':'页面','参考原名':None,'工作簿位置':[]}

    deviations = []
    checks = Counter()
    def check(origin, identity, value):
        if identity in entries:
            checks[origin] += 1
            if value != entries[identity]['项目名']:
                deviations.append([origin,identity,value,entries[identity]['项目名']])

    for file, branch in [('combat_catalog','items'),('system_catalog','entries'),('world_catalog','records'),
                         ('original_names','records'),('art_requirements','requirements'),('art_requirements','skin_candidates')]:
        for row in read(DATA/(file+'.json'))[branch]:
            check(file+'.'+branch,row.get('content_id') or row.get('id'),row['new_name'])
    sheets = {'术式与构筑','角色与成长','地图敌人与首领','界面与文案','系统与验收','美术需求','外观取舍'}
    for sheet,number,row in workbook_rows(XLSX,sheets,6):
        identity, name = row['A'].removeprefix('REQ_'),row.get('C')
        if identity in entries:
            check('工作簿/'+sheet,identity,name)
            entries[identity]['工作簿位置'].append(f'{sheet}!C{number}')

    artbook = PACK/'美术资源/秘法远征_策划与美术制作总表.xlsx'
    mappings = {r['source_id']:r for r in read(DATA/'art_requirements.json')['source_mapping']}
    for sheet,number,row in workbook_rows(artbook,{'制作需求','进度交付','外观候选','内容映射'},8):
        origin = '策划美术总表/'+sheet
        if sheet == '内容映射':
            expected = ' / '.join(mappings[row['A']]['plan_new_names'])
            checks[origin] += 1
            if row['E'] != expected:
                deviations.append([origin,number,row['E'],expected])
        else:
            identity, name = (row['B'],row['D']) if sheet=='制作需求' else (row['A'].removeprefix('REQ_'),row['B'])
            check(origin,identity,name)

    refs = read(HERE/'参照_官方英简专名.json')['records']
    original_by_name = defaultdict(list)
    chinese_by_name = defaultdict(list)
    for row in refs:
        for alias in english_forms(row['en']):
            original_by_name[alias].append(row)
        chinese_by_name[key(row['zh_cn'])].append(row)
    collisions = []
    fragments = []
    for identity,entry in entries.items():
        new = key(entry['项目名'])
        forms = english_forms(entry['参考原名'])
        if identity == 'D_TITLE_001':
            forms.update(english_forms('The Spell Brigade'))
        mapped = {r['zh_cn'] for form in forms for r in original_by_name.get(form,[])}
        entry['同对象可对上的官中名'] = sorted(mapped)
        for other in chinese_by_name.get(new,[]):
            collisions.append([identity,entry['项目名'],other['en'],other['zh_cn'],other['source_url_zh']])
        fragments.extend([identity,entry['项目名'],other] for other in sorted(mapped)
                         if key(other) != new and min(len(key(other)),len(new))>=2 and
                         (key(other) in new or new in key(other)))
    return {'比对口径':'全名按 Unicode NFKC、大小写、空白和标点归一；全部项目名与全部已核参照交叉比对。同对象另按英文名/登记别名关联。',
            '基准登记数':sum(i['登记来源']=='name_index' for i in entries.values()),
            '外观登记数':sum(i['登记来源']=='art_name_extensions' for i in entries.values()),
            '页面数':len(pages), '复核项目行数':len(entries), '官方英简参照条数':len(refs),
            '项目行中可按英文或登记别名对上官中原名':sum(bool(i['同对象可对上的官中名']) for i in entries.values()),
            '跨全部参照完全同名':collisions,'同对象全称包含关系':fragments,
            '目录和工作簿逐处一致性检查':dict(checks),'名称不一致':deviations,'逐项':entries}


if __name__ == '__main__':
    report = audit()
    (HERE/'逐项命名核对.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='逐项'},ensure_ascii=False))
    raise SystemExit(bool(report['跨全部参照完全同名'] or report['名称不一致']))
