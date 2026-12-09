"""Compare the six actual Cardinal captures at original screen coordinates."""
from collections import Counter
import json
from pathlib import Path
import sys
from PIL import Image


def pixels(image,box):
    return list(image.crop(box).convert('RGB').get_flattened_data())


def describe(a,b,box):
    left,right=pixels(a,box),pixels(b,box)
    differences=[max(abs(c-d) for c,d in zip(x,y)) for x,y in zip(left,right)]
    return {'roi':box,'pixels':len(left),'old_mode':Counter(left).most_common(1)[0][0],
            'new_mode':Counter(right).most_common(1)[0][0],
            'exact_fraction':round(differences.count(0)/len(left),6),
            'within_3_fraction':round(sum(x<=3 for x in differences)/len(left),6)}


def bright_bounds(image,box):
    mask=Image.frombytes('L',(box[2]-box[0],box[3]-box[1]),
        bytes(255 if min(px)>208 and max(px)-min(px)<30 else 0 for px in pixels(image,box)))
    bounds=mask.getbbox()
    return [bounds[0]+box[0],bounds[1]+box[1],bounds[2]+box[0],bounds[3]+box[1]] if bounds else None


def pair(source,current):
    pairs=[]
    for seat in (1,2):
        for event in ('expansion_level_3','expansion_imprint','expansion_level_5'):
            old,=source.glob(f'*_p{seat}_{event}.png')
            new,=current.glob(f'*_p{seat}_{event}.png')
            with Image.open(old) as a,Image.open(new) as b:
                assert a.size==b.size==(1280,720)
                regions=[]
                for index,center in enumerate((455,640,825),start=1):
                    frame=(center-88,312,center+87,430)
                    icon=(center-52,326,center-31,347)
                    dark=(center-65,399,center+30,405)
                    regions.append({'button':index,'icon_core':describe(a,b,icon),
                        'plate_core':describe(a,b,dark),'button_frame':describe(a,b,frame),
                        'bright_bounds_before':bright_bounds(a,frame),'bright_bounds_after':bright_bounds(b,frame)})
                pairs.append({'seat':seat,'event':event,'old':old.name,'new':new.name,'buttons':regions,
                    'main_plate_core':describe(a,b,(385,281,515,292))})
    return pairs


if __name__=='__main__':
    before,after,out=map(Path,sys.argv[1:])
    rows=pair(before,after)
    out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
