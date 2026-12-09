"""Match the real, versioned model/material/texture graph to both recorded heap streams."""
import argparse
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import zlib
import msgpack


here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
reader_path=here.parent/'提交调用栈与页差/核对贴图文件和解压申请.py'
spec=importlib.util.spec_from_file_location('container_reader',reader_path)
decoder=importlib.util.module_from_spec(spec);spec.loader.exec_module(decoder)


def streams(path):
    with path.open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    result=[]
    for i,row in enumerate(rows):
        if row['kind']!='shared_texture2d_and_repository' or int(row['size_B']) not in (44539,69564):
            continue
        qpc,tid=int(row['qpc']),row['tid']
        seq=[]
        for other in rows[i+1:]:
            if int(other['qpc'])-qpc>4000:
                break
            if other['tid']!=tid:
                continue
            if other['kind']=='shared_texture2d_and_repository' and int(other['size_B'])>=30000:
                break
            if other['kind']=='texture_slice_and_lz4':
                seq.append(int(other['size_B']))
        result.append(dict(qpc=qpc,tid=int(tid),repository_bytes=int(row['size_B']),slice_bytes=seq))
    return result


def main(game):
    shop=game/'Package/ExternalResource/shop/shop_index'
    shop_data=json.loads(zlib.decompress(shop.read_bytes()))
    cache=game/'LocalData/OfficialShopResource'
    installed=json.loads((cache/'patchlist_windows64_normal.txt').read_bytes())['common']
    catalog=project.parent/'官方美术资源/metadata/editor_model'
    alias=msgpack.unpackb(catalog.read_bytes(),strict_map_key=False)
    model=alias[203042]['model_id']
    assert model==506058
    bundle=project/'playtest_assets/mp_001'
    files=json.loads((bundle/'manifest.json').read_bytes())['files']
    art=json.loads((project.parent/'Y3_FBX/角色/506058/report.json').read_bytes())
    material=art['materials'][0]
    material_id=material['guid']
    assert material_id in shop_data['model_ids'][str(model)]['guid_list']
    mat_bytes=(bundle/material_id[:2]/material_id).read_bytes()
    if mat_bytes.startswith(b'ZZZ4'):
        mat_bytes=decoder.unpack_zzz4(mat_bytes)
    actual={}
    for slot,guid in re.findall(rb'(tBaseMap|tMixMap)=([a-z0-9-]{36})',mat_bytes):
        slot,guid=slot.decode(),guid.decode()
        assert guid in material['textures'][slot]
        entry=shop_data[guid]
        assert entry['type']=='Texture'
        file=entry['download_guid']
        raw=(bundle/file).read_bytes()
        assert (cache/'OfficialShop.local'/file).read_bytes()==raw
        assert installed[file]==files[file]==[hashlib.md5(raw).hexdigest(),len(raw)]==[entry['md5'],entry['len']]
        owners=[(kind,ident) for kind in shop_data if kind.endswith('_ids') for ident,asset in shop_data[kind].items()
                if guid in asset.get('guid_list',())]
        assert owners==[('model_ids',str(model))],owners
        mips=decoder.mip_headers(bundle/file)
        actual[len(raw)-56]=dict(slot=slot,guid=guid,file_bytes=len(raw),md5=entry['md5'],
            sha256=hashlib.sha256(raw).hexdigest(),catalog_owners=owners,decoded_mips=mips,
            expected_lz4_requests=[m['decoded_B']+46 for m in mips if m['encoding']=='ZZZ4'])
    assert set(actual)=={44539,69564}
    observed={}
    for name in ['提交调用栈与页差','视野参数同体量对照']:
        rows=streams(here.parent/name/'纹理读取逐笔申请.csv')
        assert {r['repository_bytes'] for r in rows}==set(actual)
        for row in rows:
            a=actual[row['repository_bytes']]
            assert a['expected_lz4_requests']==row['slice_bytes'],(name,row,a['expected_lz4_requests'])
            row['material_slot']=a['slot']
        observed[name]=rows
    out=dict(editor_model=203042,source_model=model,material=material_id,
             shop_index_sha256=hashlib.sha256(shop.read_bytes()).hexdigest(),
             editor_alias_source_sha256=hashlib.sha256(catalog.read_bytes()).hexdigest(),
             textures_by_repository_allocation=actual,captured_reads=observed)
    (here/'模型材质与两房实测申请.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n','utf-8')
    print('editor/source',203042,model,'material',material_id)
    for key,a in actual.items():print(a['slot'],a['guid'],a['file_bytes'],key,a['expected_lz4_requests'])
    for name,rows in observed.items():print(name,len(rows),'complete same-thread file and slice sequences')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('game',type=Path,help='Y3 directory containing Package and LocalData')
    main(p.parse_args().game)
