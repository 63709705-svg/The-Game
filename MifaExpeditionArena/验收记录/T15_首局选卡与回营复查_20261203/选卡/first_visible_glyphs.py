"""Compare first-round selectable card strings to earlier native-visible offer sequences at the same style."""
import csv
from collections import defaultdict
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
FOCUS={('4','r1.level7'),('1','r1.level12'),('2','r1.level12')}
rows=defaultdict(list)
with (HERE/'native_order_visible.tsv').open(encoding='utf8') as stream:
    for seat,batch,handle,font,rgb,text in csv.reader(stream,delimiter='\t'):
        rows[seat,batch].append((handle,font,rgb,text))
prior=defaultdict(set)
prior_string=defaultdict(set)
known_size=defaultdict(set)
seen_offer=defaultdict(list)
out={}
for (seat,batch),items in rows.items():
    details=[]
    for handle,font,rgb,text in items:
        letters=set(text.replace(' ',''))
        details.append(dict(handle=int(handle),font=int(font),rgb=rgb,text=text,
                            same_string_at_same_style=text in prior_string[seat,font,rgb],
                            new_at_same_font_and_color=''.join(sorted(letters-prior[seat,font,rgb])),
                            new_at_same_font=''.join(sorted(letters-known_size[seat,font]))))
    if (seat,batch) in FOCUS:
        out[seat+'/'+batch]=dict(previous_menus=seen_offer[seat].copy(),pieces=details,
            pieces_covered=sum(not v['new_at_same_font_and_color'] for v in details),
            pieces_with_same_full_string=sum(v['same_string_at_same_style'] for v in details),
            new_at_same_size=''.join(sorted({c for v in details for c in v['new_at_same_font']})))
    for _,font,rgb,text in items:
        letters=set(text.replace(' ',''))
        prior[seat,font,rgb].update(letters)
        prior_string[seat,font,rgb].add(text)
        known_size[seat,font].update(letters)
    seen_offer[seat].append(batch)
(HERE/'首局慢牌此前可见文字.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n','utf8')
for key,v in out.items():
    print(key,len(v['pieces']),v['pieces_covered'],v['pieces_with_same_full_string'],v['new_at_same_size'])
    print([(x['text'],x['new_at_same_font_and_color']) for x in v['pieces'] if x['new_at_same_font_and_color']])
