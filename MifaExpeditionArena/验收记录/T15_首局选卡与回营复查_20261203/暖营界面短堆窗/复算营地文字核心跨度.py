"""Measure the core strokes in the two known label rectangles in original 1280x705 account screenshots."""
from pathlib import Path
import hashlib
import json
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/'局外成长与跨局继承_20261126'
PHOTOS=['珠猎任务条件','任务完成','读取失败重试','购买写入失败','研习保存中','铸辉币不足','购买第五级前',
        '新档准备','结算返回准备','重进准备页','锋研购买后','锋研已满级','购买锋研','历史档迁移后']
SHADES=[(175,195,194),(250,174,143),(246,205,119)]


def run():
    report={}
    for name in PHOTOS:
        file=SOURCE/(name+'.png')
        with Image.open(file) as im:
            raw=np.asarray(im.convert('RGB')).astype(int)
        h,w=raw.shape[:2]
        assert (w,h)==(1280,705)
        scale=h/1080
        row={'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'size':[w,h]}
        for field,x,y,width in [('third',125,-93,614),('status',-150,-206,623)]:
            left=round(w/2+(x-width/2)*scale)-2
            right=round(w/2+(x+width/2)*scale)-3
            center=round(h/2-y*scale)
            crop=raw[center-12:center+13,left:right]
            core=np.logical_or.reduce([np.max(abs(crop-np.array(c)),axis=2)<10 for c in SHADES])
            ys,xs=np.nonzero(core)
            row[field]=dict(x_px=[int(xs.min()+left),int(xs.max()+left)],y_px=[int(ys.min()+center-12),int(ys.max()+center-12)],
                            visible_core_design_units=round(float(xs.max()-xs.min()+1)/scale,3))
        report[name]=row
    (HERE/'旧原图营地文字核心跨度.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print({k:max(r[k]['visible_core_design_units'] for r in report.values()) for k in ['status','third']})


if __name__=='__main__':run()
