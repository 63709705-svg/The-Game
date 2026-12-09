"""Recheck native two-seat input receipts and compare the open/closed images."""
from pathlib import Path
from hashlib import sha256
import importlib.util
import json
import os
import sys
from PIL import Image

def load_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def file_info(path, anchor):
    return {'path':os.path.relpath(path,anchor).replace('\\','/'),'sha256':sha256(path.read_bytes()).hexdigest()}

def window_click(row):
    return {'seat':row['seat'],'slot':row['slot'],'button':row['button'],'success':row['success'],
            'xy':[row['x'],row['y']],'client_size':row['client_size'],
            'foreground_hit':row['foreground']==row['hit_root']==row['window_id'],
            'mouse_down_count':row['down']['accepted'],'mouse_up_count':row['up']['accepted'],
            'batch':row['native_receipt']['batch'],'option':row['native_receipt']['option'],
            'before':row['native_receipt']['before_count'],'after':row['native_receipt']['after_count']}

def one_pair(before,after,seat,compare,verify):
    images={}
    for era,folder in [('before',before/'截图'),('after',after/'双端原生截图')]:
        for state in ('open','after'):
            path,=folder.glob(f'*_p{seat}_card_{state}.png')
            with Image.open(path) as img:
                assert img.size==(1280,720)
                images[era,state]=img.convert('RGB')
    prev,now,closed=images['before','open'],images['after','open'],images['after','after']
    peer=verify['clients'][f'P{seat}']
    native=peer['native_choice_trace']
    checks={
        'local_ready':native['INPAIR_CARD_READY'],'local_send':native['CHOICE_INPUT_SENT'],
        'sync_accepted':[{'source':r['source'],'option':r['option'],'accepted':r['accepted'],'reason':r['reason']} for r in native['CHOICE_INPUT_SYNC']],
        'local_motion':peer[f'P{seat}']['choice'],'suite_end':peer['suite_end']
    }
    boxes={'main_plate':(385,281,515,292),'subtitle':(545,290,735,310),'member_line':(505,442,775,465)}
    for j,x in enumerate((455,640,825),start=1):
        boxes[f'button_{j}']=(x-88,312,x+87,430)
        boxes[f'glyph_{j}']=(x-52,326,x-31,347)
        boxes[f'action_{j}']=(x-18,406,x+18,425)
    out={}
    for name,box in boxes.items():
        out[name]={'old_to_candidate_open':compare.describe(prev,now,box),
                   'candidate_open_to_closed':compare.describe(now,closed,box)}
        if name.startswith('button_'):
            out[name]['bright_bounds_old_open']=compare.bright_bounds(prev,box)
            out[name]['bright_bounds_candidate_open']=compare.bright_bounds(now,box)
    source=[]
    for (era,state),im in images.items():
        folder=(before/'截图') if era=='before' else (after/'双端原生截图')
        path,=folder.glob(f'*_p{seat}_card_{state}.png')
        source.append({'version':era,'state':state,**file_info(path,after)})
    return {'seat':seat,'images':source,'original_pixel_coordinates_half_open':out,'native_checks':checks}

def main():
    before,after=map(Path,sys.argv[1:])
    util=after.parent.parent/'核对六幅卡面实际图标与按钮.py'
    spec=importlib.util.spec_from_file_location('native_plate_pixel_compare',util)
    compare=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compare)
    verify=load_json(after/'逐项复算.json')
    old_clicks=before/'同权限窗口点击回执.json'
    new_clicks=after/'window_input.json'
    rows=[one_pair(before,after,seat,compare,verify) for seat in (1,2)]
    result={'purpose':'同一双端输入用例的实际点击、同一第2级通用卡与原屏坐标对照。旧房来自11月27日，不是只替换一个脚本的构建。原988b六张扩展图与四人选卡时延另验。','old_os_click_file':file_info(old_clicks,after),'new_os_click_file':file_info(new_clicks,after),'old_os_clicks':list(map(window_click,load_json(old_clicks)['clicks'])),'new_os_clicks':list(map(window_click,load_json(new_clicks)['clicks'])),'rows':rows,'peer_agreement_card':verify['checks']['选卡点击']['peer']}
    for row in rows:
        assert all(c['accepted']=='1' for c in row['native_checks']['sync_accepted'])
        assert row['native_checks']['local_motion']['move_commands']==0
    out=after/'真实点击与两端原图逐项对照.json'
    out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    for row in rows:
        for name,metric in row['original_pixel_coordinates_half_open'].items():
            print(row['seat'],name,metric['old_to_candidate_open']['exact_fraction'],metric['old_to_candidate_open']['within_3_fraction'],metric['candidate_open_to_closed']['exact_fraction'],metric.get('bright_bounds_old_open',''),metric.get('bright_bounds_candidate_open',''))

if __name__=='__main__':
    main()

