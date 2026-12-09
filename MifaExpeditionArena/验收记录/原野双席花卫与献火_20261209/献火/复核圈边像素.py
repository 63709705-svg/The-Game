"""Compare the rendered ring with all 48 projected edges in the native client screenshots."""
import argparse
import json
import math
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent / '单人备用'
BEFORE = ROOT / '388c3ee6e68e43b4b948c577e9fcb84b'
AFTER = ROOT / 'e891387a342d4955bf5665a573e59668'
INK = (105, 241, 183)


def capture(room, stage, seat=1):
    file, = room.glob(f'*_p{seat}_{stage}.png')
    with Image.open(file) as image:
        return image.convert('RGB')


def ink_difference(rgb):
    return max(abs(a-b) for a,b in zip(rgb, INK))


def sample_edges(image, view):
    w,h = image.size
    vw,vh = view['viewport']
    outline = [(x*w/vw, (vh-y)*h/vh) for x,y in view['vertices']]
    hits = []
    for (a,b),(c,d) in zip(outline, outline[1:]+outline[:1]):
        count = 0
        for fraction in (.15,.35,.50,.65,.85):
            x,y = round(a+(c-a)*fraction), round(b+(d-b)*fraction)
            nearby = (image.getpixel((px,py))
                      for px in range(max(0,x-3), min(w,x+4))
                      for py in range(max(0,y-3), min(h,y+4))
                      if math.hypot(px-x,py-y)<=3)
            if any(ink_difference(rgb)<=25 for rgb in nearby):
                count += 1
        hits.append(count)
    return {'边数':len(hits), '每边采样':5, '命中点':sum(hits),
            '至少3点命中的边':sum(n>=3 for n in hits), '逐边命中点':hits}


def audit_pair(room):
    results = json.loads((room/'firerite_results.json').read_bytes())
    if results['room'] != room.name or [s['seat'] for s in results['seats']] != [1, 2]:
        raise ValueError('双端证据的房号或席位不匹配')
    output = {}
    for client in results['seats']:
        seat = client['seat']
        samples = {}
        for stage in ('open','three'):
            image = capture(room,stage,seat)
            view = client['projected_ring'][stage+'_hud']
            samples[stage] = sample_edges(image,view)
        output['P'+str(seat)] = samples
    return output


def audit_solo():
    projection = json.loads((AFTER/'solo_results.json').read_bytes())['projected_ring']
    output = {'描边RGB':list(INK), '投影附近像素判定':'半径3像素，RGB各通道误差不超过25',
              '近处':sample_edges(capture(AFTER,'open'),projection['open']),
              '远处':sample_edges(capture(AFTER,'far'),projection['far'])}
    for room,stages in [(BEFORE,('open',)),(AFTER,('open','far','awards','after','restart'))]:
        for stage in stages:
            image = capture(room,stage)
            colors = image.getcolors(image.width*image.height)
            output.setdefault('全图描边色像素数_RGB各通道误差不超过2',{})[room.name+'_'+stage] = sum(
                n for n,rgb in colors if ink_difference(rgb)<=2)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pair', type=Path, help='归档的双席房号目录')
    args = parser.parse_args()
    result = audit_pair(args.pair) if args.pair else audit_solo()
    print(json.dumps(result, ensure_ascii=False, indent=2))
