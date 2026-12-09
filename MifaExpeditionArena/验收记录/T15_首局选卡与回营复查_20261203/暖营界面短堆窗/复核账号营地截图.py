"""Check archived account camp lettering at two different native window heights."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, ImageFilter

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PROJECT=BASE.parents[1]
OLD=PROJECT/'验收记录/局外成长与跨局继承_20261126'
module=importlib.util.spec_from_file_location('camp_pixel_regions',HERE/'复核营地文字原图.py')
view=importlib.util.module_from_spec(module)
module.loader.exec_module(view)
INDEX={v['source'].split('_',2)[-1][:-4]:(k,v) for k,v in view.read(OLD/'界面截图索引.json').items()}
ALIASES={'ready':'prepare','load_retry':'read_error','saving':'before_max'}
PAGES={'tasks','insufficient','read_error','purchase_retry','max_rank','migrated','before_max','purchase_error',
       'unlocked','prepare','ranking','bought','returned','reopened'}
REGIONS={'first':(-182,432,10,17,[view.MINT]),'second':view.ROLE_REGIONS['second'],
         'third':view.ROLE_REGIONS['third'],'status':view.ROLE_REGIONS['status']}

def enlarged(mask):
    return np.asarray(Image.fromarray(mask.astype('uint8')*255).filter(ImageFilter.MaxFilter(5)))>0

def compare_line(before,after,key):
    a,_,_,ab=view.area(before,REGIONS[key])
    b,_,_,bb=view.area(after,REGIONS[key])
    assert ab is not None and bb is not None
    scaled=np.asarray(Image.fromarray(a.astype('uint8')*255).resize((b.shape[1],b.shape[0]),Image.Resampling.NEAREST))>0
    # Check both directions. Dilation allows two screen pixels for quantisation, hinting and antialiasing.
    expanded_a=enlarged(scaled);expanded_b=enlarged(b)
    shifts=[]
    for dy in (-2,-1,0,1,2):
        for dx in (-2,-1,0,1,2):
            moved=np.roll(scaled,(dy,dx),axis=(0,1));wide=np.roll(expanded_a,(dy,dx),axis=(0,1))
            if dy>0:moved[:dy]=False;wide[:dy]=False
            if dy<0:moved[dy:]=False;wide[dy:]=False
            if dx>0:moved[:,:dx]=False;wide[:,:dx]=False
            if dx<0:moved[:,dx:]=False;wide[:,dx:]=False
            old_inside=np.logical_and(moved,expanded_b).sum()/scaled.sum()
            new_inside=np.logical_and(b,wide).sum()/b.sum()
            shifts.append((min(old_inside,new_inside),old_inside,new_inside,dx,dy))
    _,left,right,dx,dy=max(shifts)
    def logical_bounds(box,im):
        h,w=im.shape[:2]
        return [round((box[0]-w/2)*1080/h,2),round((box[2]-w/2)*1080/h,2)]
    old_bounds=logical_bounds(ab,before);new_bounds=logical_bounds(bb,after)
    margin=None
    if key in ('third','status'):
        end=360 if key=='third' else 17.5
        margin=round(after.shape[1]/2+end*after.shape[0]/1080)-bb[2]
    return dict(old_ink=int(a.sum()),new_ink=int(b.sum()),old_bounds=ab,new_bounds=bb,
                old_logical_x=old_bounds,new_logical_x=new_bounds,old_covered_by_new_2px=round(float(left),5),
                new_covered_by_old_2px=round(float(right),5),alignment_shift=[dx,dy],physical_right_margin=margin)

def archive(src,out):
    target=out/src.name
    if not target.exists():shutil.copy2(src,target)
    assert view.digest(src)==view.digest(target)
    return target

def run(room,src,captures):
    out=BASE/room;out.mkdir(exist_ok=True)
    logs=list(src.glob('lua_player*.log'))
    assert len(logs)==1
    log=archive(logs[0],out)
    assert room in log.read_text(encoding='utf-8-sig',errors='replace')
    shots=sorted(captures.glob(f'account_{room}_*.png'))
    assert shots
    rows=[];all_files=[];obscured=[]
    for file in shots:
        local=archive(file,out);label=file.stem.split('_',2)[-1];ref=ALIASES.get(label,label)
        after=view.array(local)
        all_files.append(dict(name=local.name,size=after.shape[:2][::-1],sha256=view.digest(local)))
        if ref not in PAGES:continue
        old_name,meta=INDEX[ref];original=OLD/old_name
        assert view.digest(original)==meta['sha256']
        before=view.array(original)
        missing=[k for k in REGIONS if not view.area(after,REGIONS[k])[0].any()]
        if missing:
            reason='原生截图中无法提取这些行的原色笔画'
            if room=='8a8956464d694382beb87a97ba5d9bd5' and label in ('returned','bought'):
                reason='居中进度浮层和整屏压暗'
                if label=='returned':reason+='，浮层下已切到完成任务页'
            obscured.append(dict(stage=label,image=local.name,unavailable=missing,reason=reason))
            continue
        regions={key:compare_line(before,after,key) for key in REGIONS}
        state_ref=None
        if room=='07569ebf75104a2483f9c593a81652fa' and label=='purchase_retry':
            state_ref='purchase_error'
        elif room=='8f95cb64b1094471983d56e49ea16431' and label=='saving':
            state_ref='purchase_retry'
        if state_ref:
            state_name,state_meta=INDEX[state_ref]
            assert view.digest(OLD/state_name)==state_meta['sha256']
            regions['status']=compare_line(view.array(OLD/state_name),after,'status')
            regions['status']['state_matched_reference']=state_name
        rows.append(dict(stage=label,reference=old_name,old_size=before.shape[:2][::-1],
                         new_size=after.shape[:2][::-1],new_image=local.name,regions=regions))
    view.save(out/'账号各页的两行前景.json',dict(run=room,room_log=log.name,raw_account_captures=all_files,pages=rows,
        incomplete_visuals=obscured,
        method='Independent native ink extraction, mask comparison after scaling by each client height; two-pixel matching radius.'))
    txt=['# 独立账户房的营地文字原图','',
        f'本房封存 {len(shots)} 张原生账户截图。按状态找到 {len(rows)} 张营地图，实际截图分辨率和历史原图分别列出。'
        '在各自原分辨率上提取文字前景和实际右侧余量，再按窗口高度换算笔画位置。'
        '“双向覆盖”是在两像素容差下，修前、修后的笔画各自能在另一张图里找到对应像素的比例，表内列两者的较小值。'
        '[全部逐字行数据、原图尺寸和指纹](账号各页的两行前景.json) · [本房原生游戏日志]('+log.name+')','',
        '| 原图场景 | 修前 / 修后图高（px） | 第三行 / 状态行右侧余量（px） | 第三行 / 状态行双向覆盖 |',
        '|---|---:|---:|---:|']
    for r in rows:
        a,b=(r['regions'][k] for k in ('third','status'))
        cover=lambda s: min(s['old_covered_by_new_2px'],s['new_covered_by_old_2px'])
        txt.append(f"| [{r['stage']}]({r['new_image']}) | {r['old_size'][1]} / {r['new_size'][1]} | {a['physical_right_margin']} / {b['physical_right_margin']} | {cover(a):.2%} / {cover(b):.2%} |")
    if room=='8a8956464d694382beb87a97ba5d9bd5':
        txt+=['','在两张原尺寸图上复看，未解锁任务页第三行均完整显示“奖励　珠猎：逐影珠优先追击当前生命最高的敌人。”，状态行显示“结算入档后，珠猎将加入下一局的封像奖励。”，句末句号均可见。铸辉币不足页也完整显示起始伤害“10 → 10.7”和“还差 100 枚。”。']
    elif room=='07569ebf75104a2483f9c593a81652fa':
        txt+=['','首进程的胜利结算、返回准备、已解锁任务、研习、购买后与重试原图均已落盘。购买重试时本次显示红色的保存失败文案，状态行与历史“购买写入失败”原图配对。']
    elif room=='8f95cb64b1094471983d56e49ea16431':
        txt+=['','临近满级时的保存中画面，研习内容与历史“购买第五级前”原图配对，黄色的状态行与历史“研习保存中”原图配对。']
    for scene in obscured:
        txt+=['',f"[{scene['stage']}]({scene['image']}) 的原图存在{scene['reason']}，未计入可独立量化的页面。"]
    txt+=['','本表按本房实际存在的截图计数。账户整项的完成情况由普通首进、再次开局与边界房各自的监督回执核对。','']
    (out/'账号各页营地文字.md').write_text('\n'.join(txt),encoding='utf8')
    print('\n'.join(txt[5:-2]))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room');p.add_argument('--project',required=True,type=Path);p.add_argument('--captures',required=True,type=Path)
    a=p.parse_args();run(a.room,a.project/'maps/EntryMap/script/.log'/a.room,a.captures)
