"""Read the two native movement logs, lens receipt, native world probes and the first-frame PNG."""
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean
from PIL import Image

evidence = Path(__file__).resolve().parent
archive = evidence.parents[1]
project = archive.parent
motion = archive / 'T02-06_双端输入_20261127/04_前台点卡复测'
camera = archive / 'T02-C3_窗口镜头_20261127/03_正式镜头复测'
boss = archive / 'T14-05_06_首领弹路复测_20261208/双边描边复测'
read = lambda file: json.loads(file.read_text(encoding='utf-8-sig'))
def records(file, event):
    return [dict(re.findall(r'(\w+)=([^\s]+)',line)) for line in file.read_text(encoding='utf-8-sig').splitlines()
            if f'event={event} ' in line]

motion_receipt = read(motion/'逐项复核.json')
speed = {}
for viewer in (1,2):
    raw = motion/'日志'/motion_receipt['files'][f'P{viewer}']['file']
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == motion_receipt['files'][f'P{viewer}']['sha256']
    samples = records(raw,'INPAIR_SAMPLE')
    values = {}
    for seat in (1,2):
        for label in ['axis','diagonal']:
            first,last = motion_receipt['clients'][f'P{viewer}'][f'P{seat}']['speed'][label]['ticks']
            points = []
            for t in [first,last]:
                row = next(r for r in samples if r['player']==str(seat) and r['stage']==label and int(r['tick'])==t)
                points.append([float(row['x']),float(row['y'])])
            duration = (last-first)/20
            velocity = math.dist(*points)/duration
            assert duration == 1 and abs(velocity-200) < .005
            values[f'P{seat}_{label}'] = dict(ticks=[first,last],points_cm=points,cm_per_s=round(velocity,5))
    speed[f'view{viewer}']=values
assert speed['view1']==speed['view2']
lens = read(camera/'逐项复核.json')
assert hashlib.sha256((camera/'日志'/lens['native_log']['file']).read_bytes()).hexdigest()==lens['native_log']['sha256']
assert all(lens['checks'].values())
base=lens['baseline']
assert (base['yaw_deg'],base['pitch_deg'],base['fov_deg'],base['effective_m'])==(270,56,35,31)
prefab=read(project/'maps/EntryMap/ui/prefab/mifa_barrage_stroke.json')
assert prefab['data']['anchor']['items']==[.5,.5] and prefab['data']['scale']['items']==[1,1]
native=boss/'P1.log'
edge_receipt=read(boss/'边界核验.json')['edges']['barrage_boundary']
probes={}
for row in records(native,'BOSS_EDGE_PROBE'):
    label=row['mode']
    x,y,ox,oy,dx,dy=map(lambda k:float(row[k]),['x','y','ox','oy','dx','dy'])
    offset=abs((x-ox)*dy-(y-oy)*dx)/math.hypot(dx,dy)
    radius=float(row['radius'])
    damage=edge_receipt[label]['damage_at_original_position']
    assert edge_receipt[label]['key']==row['key'] and offset==float(row['offset'])
    assert radius==47 and (offset<=radius)==(damage>0)
    probes[label]=dict(offset_cm=offset,radius_cm=radius,damage=damage)
assert set(probes)=={'inside','outside'}
png=Image.open(boss/'barrage.png').convert('RGB')
w,h=png.size
wire=next(r for r in records(native,'BOSS_EDGE_PIXELS') if r['label']=='barrage' and r['lane']=='2')
ui_w,ui_h=int(wire['width']),int(wire['height'])
ends=[list(map(float,p.split(','))) for p in wire['points'].split('|')]
cross_sections = []
for y in [445,490,535,580]:
    expected=[]
    for x1,y1,x2,y2 in ends:
        y1,y2=h*(1-y1/ui_h),h*(1-y2/ui_h)
        expected.append((x1+(y-y1)/(y2-y1)*(x2-x1))*w/ui_w)
    actual=[]
    for x in expected:
        nearby=[i for i in range(round(x)-4,round(x)+5)
                if max(abs(a-b) for a,b in zip(png.getpixel((i,y)),(255,158,44)))<=20]
        assert nearby
        actual.append(mean(nearby))
    expected_width=abs(expected[2]-expected[1])
    measured_width=abs(actual[2]-actual[1])
    assert max(abs(a-b) for a,b in zip(expected,actual))<=2
    cross_sections.append(dict(png_y=y,predicted_x_px=expected,observed_core_x_px=actual,
                               projected_width_px=expected_width,measured_width_px=measured_width,
                               measured_px_per_world_cm=measured_width/(2*radius)))
report=dict(world_length_unit='cm',clock_hz=20,speed=speed,camera_baseline=base,
            prefab_key=prefab['key'],prefab_anchor=prefab['data']['anchor']['items'],probes=probes,
            png_size=[w,h],ui_size=[ui_w,ui_h],camera_baseline_room=lens['run'],
            movement_room=motion_receipt['run'],projection_room=wire['run'],cross_sections=cross_sections)
(evidence/'独立尺度复算.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print([(r['png_y'],round(r['projected_width_px'],3),round(r['measured_width_px'],3)) for r in cross_sections])
