"""Compare unchanged centre glyphs with the six archived real Y3 screenshots; permit reporting sub-pixel differences."""
import argparse
from collections import Counter
import json
from pathlib import Path
from PIL import Image, ImageChops

OUT=Path(__file__).resolve().parent
def mask(im,box):
    crop=im.convert('RGB').crop(box)
    # Both centre lines use RGB 171,197,193. Keep the bright part of that tint;
    # this rejects background plates, white UI outlines, coloured card icons and terrain.
    bytes_=bytes(255 if 90<=r<183 and 109<=g<211 and 107<=b<207 and 12<=g-r<=39 and -4<=g-b<=13
                 else 0 for r,g,b in crop.getdata())
    return Image.frombytes('L',crop.size,bytes_)
def shift(mask,dx,dy):
    shifted=Image.new('L',mask.size); shifted.paste(mask,(dx,dy));return shifted
def count(mask):
    return mask.histogram()[255]
def compare(source,new):
    pairs=[]
    for seat in (1,2):
        for event in ('expansion_level_3','expansion_imprint','expansion_level_5'):
            old,=source.glob(f'*_p{seat}_{event}.png')
            current,=new.glob(f'*_p{seat}_{event}.png')
            with Image.open(old) as a, Image.open(current) as b:
                assert a.size==b.size==(1280,720)
                # The plate covers both ROIs at either seat. Leave out its soft outer edge.
                groups=[]
                for label,box in [('队伍副标题',(470,287,810,311)),('成员状态',(418,439,862,467))]:
                    x,y=mask(a,box),mask(b,box)
                    def different(dx,dy):
                        other=shift(y,dx,dy)
                        return count(ImageChops.difference(x,other))
                    best,dx,dy=min((different(dx,dy),dx,dy) for dx in (0,-1,1) for dy in (0,-1,1))
                    before,after=count(x),count(y)
                    assert before>100 and after>100, (seat,event,label,before,after)
                    groups.append(dict(label=label,roi_xyxy=box,old_pixels=before,new_pixels=after,
                        old_bounds=x.getbbox(),new_bounds=y.getbbox(),same_position_xor=different(0,0),
                        best_shift_xy=[dx,dy],best_xor_pixels=best,
                        best_dice=round(1-best/(before+after),6)))
                pairs.append(dict(seat=seat,case=event,old=old.name,new=current.name,lines=groups))
    return pairs
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old',type=Path);parser.add_argument('new',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args()
    rows=compare(args.old,args.new)
    args.out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n','utf8')
    print([(r['seat'],r['case'],[(x['best_dice'],x['best_shift_xy']) for x in r['lines']]) for r in rows])

