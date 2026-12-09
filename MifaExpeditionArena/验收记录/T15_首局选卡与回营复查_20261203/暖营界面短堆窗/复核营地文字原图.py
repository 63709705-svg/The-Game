"""Compare native camp ink at the original screen scale and match it to the two owners."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
EVIDENCE=HERE.parent
PROJECT=EVIDENCE.parents[1]
OLD="276091cb51b94099846e4a2072976bda"
ARCHIVE=PROJECT/"验收记录/T16-04_闻烛与赫照双席占位_20261202/双席实机"/OLD
INK=(240,245,237)
DIM=(175,195,194)
MINT=(123,231,207)
GOLD=(246,205,119)
ERROR=(250,174,143)
ROLE_REGIONS={
    'heading':(-182,432,65,22,[INK]), 'first_role':(-154,62,8,14,[INK]),
    'second_role':(145,362,8,14,[INK]), 'second':(-182,432,-44,17,[INK]),
    'third':(-182,432,-93,17,[DIM]), 'status':(-462,162,-206,17,[DIM,ERROR,GOLD]),
    'start':(244,420,-207,16,[INK]),
}

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def digest(p):return sha256(p.read_bytes()).hexdigest()
def array(p):
    with Image.open(p) as im:return np.asarray(im.convert('RGB'),dtype=np.int16)
def area(image, spec):
    h,w=image.shape[:2]
    l,r,y,dy,tints=spec
    s=h/1080
    x1,x2=round(w/2+l*s),round(w/2+r*s)
    y1,y2=round(h/2-(y+dy)*s),round(h/2-(y-dy)*s)
    pixels=image[y1:y2,x1:x2]
    mask=np.logical_or.reduce([np.max(abs(pixels-t),axis=2)<=21 for t in tints])
    yy,xx=np.where(mask)
    bb=[int(xx.min()+x1),int(yy.min()+y1),int(xx.max()+x1+1),int(yy.max()+y1+1)] if xx.size else None
    return mask,pixels,[x1,y1,x2,y2],bb

def compare(before,after,spec):
    assert before.shape==after.shape
    a,r0,roi,b0=area(before,spec)
    b,r1,_,b1=area(after,spec)
    both=a|b
    return dict(roi=roi,old_pixels=int(a.sum()),new_pixels=int(b.sum()),old_bounds=b0,new_bounds=b1,
                different_mask_pixels=int((a!=b).sum()),
                max_rgb_change_on_ink=int(abs(r0[both]-r1[both]).max()) if both.any() else None)

def owners(receipt):
    return [[(x['seat'],x['role'],x['starter']) for x in r['owners']] for r in receipt['rounds']]

def run(room_id,captures):
    sys.path.insert(0,str(PROJECT/'playtest_assets'))
    import verify_duoroles
    native=PROJECT/'maps/EntryMap/script/.log'/room_id
    out=EVIDENCE/room_id
    out.mkdir(exist_ok=True)
    baseline=read(ARCHIVE/'duoroles_results.json')
    receipt=verify_duoroles.verify(native)
    assert json.loads(json.dumps(receipt))==read(native/'duoroles_results.json')
    assert owners(receipt)==owners(baseline)
    assert receipt['camp_selection_input']==baseline['camp_selection_input']=='os_mouse'
    supervisor=(native/'window-input-supervisor.log').read_text(encoding='utf-8-sig')
    assert 'Supervised playtest passed.' in supervisor and 'Playtest cleanup verified: 0 processes' in supervisor
    def archive(src):
        target=out/src.name
        if not target.exists():shutil.copy2(src,target)
        assert digest(src)==digest(target)
        return target
    for n in ('duoroles_results.json','window_input.json','cleanup.json','window-input-supervisor.log',
              'window-input-driver.log','lua_player01_test_account1.log','lua_player02_test_account2.log'):
        archive(native/n)
    shots=[]
    stages=('camp_same','camp_mixed','camp_swapped')
    for seat in (1,2):
        for stage in stages:
            suffix=f'_p{seat}_{stage}.png'
            p=ARCHIVE/'原图'/('duoroles_'+OLD+suffix)
            q=archive(captures/('duoroles_'+room_id+suffix))
            source,target=array(p),array(q)
            assert source.shape[:2]==(720,1280)
            sample={k:compare(source,target,spec) for k,spec in ROLE_REGIONS.items()}
            assert all(v['old_pixels']>=12 for v in sample.values())
            physical={}
            for name,edge in [('third',360),('status',17.5)]:
                right=round(target.shape[1]/2+edge*target.shape[0]/1080)
                last=sample[name]['new_bounds'][2] if sample[name]['new_bounds'] else right+1
                physical[name]=dict(candidate_right_edge_px=right,foreground_rightmost_exclusive_px=last,
                                    right_margin_px=right-last)
            shots.append(dict(seat=seat,stage=stage,source=p.relative_to(PROJECT).as_posix(),candidate=q.name,
                before_sha256=digest(p),after_sha256=digest(q),regions=sample,right_margins=physical))
    save(out/'同席同角色营地前景.json',dict(before=OLD,after=room_id,checked_roles=owners(receipt),
        foreground_channel_tolerance=21,shots=shots,measured_input=receipt['camp_selection_input']))
    txt=['# 两席三种角色组合的营地画面','',
        '同一席位、同一实际起始角色和队伍组合配对，六张修前、六张修后原图均为 1280 × 720。两房均使用真实 Windows 点选。'
        '角色选择按钮位于空首行的位置，分别核对两枚按钮文字、当前角色说明、队员列表、底部状态和出发按钮。'
        '[双席角色与操作](duoroles_results.json) · [实际输入](window_input.json) · [逐像素记录](同席同角色营地前景.json)','',
        '| 席与角色组合 | 同位前景 / 七处 | 队员列表 / 底部状态距新右界（px） | 修后原图 |',
        '|---|---:|---:|---|']
    labels=dict(camp_same='同角色',camp_mixed='混合',camp_swapped='交换')
    for s in shots:
        cnt=sum(r['different_mask_pixels']==0 for r in s['regions'].values())
        margins=s['right_margins']
        txt.append(f"| P{s['seat']} {labels[s['stage']]} | {cnt}/7 | {margins['third']['right_margin_px']} / {margins['status']['right_margin_px']} | [本席截图]({s['candidate']}) |")
    flat=[v for s in shots for v in s['regions'].values()]
    exact=sum(v['different_mask_pixels']==0 for v in flat)
    largest=max(v['max_rgb_change_on_ink'] for v in flat)
    txt+=['',f'{exact}/{len(flat)} 处前景掩膜完全同位，笔画的 RGB 单通道最大差值为 {largest}/255。'
        '角色页的首行本来由两枚角色按钮占用，源码将空文字控件隐藏。上述像素比较覆盖实际可见的前景，右界按窗口高度换算。'
        '[监督器退出](window-input-supervisor.log) · [修前房双席实测](../../T16-04_闻烛与赫照双席占位_20261202/双席实机/'+OLD+'/duoroles_results.json)','']
    (out/'营地双席角色前景.md').write_text('\n'.join(txt),encoding='utf8')
    print('\n'.join(txt[7:13]))

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('room')
    cli.add_argument('--captures',required=True,type=Path)
    args=cli.parse_args()
    run(args.room,args.captures)
