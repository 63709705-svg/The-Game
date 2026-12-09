"""Measure native Field test stop positions against the projected official model triangles."""
import argparse
from functools import lru_cache
import json
import math
from pathlib import Path
import pickle
import struct
import sys
import zlib


def array(node, name, code):
    raw = node.child(name).props[0]
    count, compressed, size = struct.unpack_from('<III', raw, 1)
    data = raw[13:13+size]
    if compressed:
        data = zlib.decompress(data)
    return struct.unpack('<' + str(count) + code, data)


def read_mesh(path, read):
    _, roots, _ = read(path)
    objects = next(node for node in roots if node.name == b'Objects')
    triangles = []
    for mesh in objects.children:
        if mesh.name != b'Geometry' or not any(n.name == b'Vertices' for n in mesh.children):
            continue
        coords = iter(array(mesh, b'Vertices', 'd'))
        points = list(zip(coords, coords, coords))
        face = []
        for index in array(mesh, b'PolygonVertexIndex', 'i'):
            face.append(points[index if index >= 0 else -1-index])
            if index < 0:
                for i in range(1, len(face)-1):
                    triangles.append((face[0], face[i], face[i+1]))
                face = []
    if not triangles:
        raise ValueError(f'No native mesh faces in {path}')
    return triangles


def triangle_distance(vertices, point):
    signs, edges = [], []
    for a, b in zip(vertices, vertices[1:]+vertices[:1]):
        dx, dy = b[0]-a[0], b[1]-a[1]
        px, py = point[0]-a[0], point[1]-a[1]
        signs.append(dx*py-dy*px)
        span = dx*dx+dy*dy
        t = min(1, max(0, (px*dx+py*dy)/span)) if span else 0
        edges.append(math.hypot(px-t*dx, py-t*dy))
    if abs(sum(signs)) > 1e-8 and (min(signs) >= 0 or max(signs) <= 0):
        return 0
    return min(edges)


def verify(log, project, assets, models):
    sys.path.insert(0, str(assets/'conversion'))
    sys.path.insert(0, str(assets/'conversion/organize_deps'))
    from fbx_binary import read
    import msgpack
    table = msgpack.unpackb((assets/'metadata/editor_model').read_bytes(), raw=False, strict_map_key=False)
    source = pickle.loads(zlib.decompress((project/'maps/EntryMap/resourceobjectdata.data').read_bytes()))
    objects = source['resource_object'][16777216]

    @lru_cache(None)
    def mesh(model):
        path = models/'models'/str(model)/'model.fbx'
        if not path.is_file():
            path, = models.glob(f'*/{model}/model.fbx')
        return read_mesh(path, read)

    results = {}
    for line in log.read_text(encoding='utf-8-sig', errors='replace').splitlines():
        if 'event=FIELD_TEST ' not in line:
            continue
        row = dict(word.split('=', 1) for word in line.split() if '=' in word)
        if row['name'] not in ('rock_stops','stump_stops','pillar_stops'):
            continue
        point = float(row['stop_x']), float(row['stop_y'])
        gap = math.inf
        for obj in (o for o in objects if row['id'] in o['name'].split()):
            model = obj['entity_id']
            size = table[model]['size']*100
            sx, _, sz = obj['scale']
            cx, _, cz = obj['pos']
            # Positive yaw rotates about Y in native model space. Map coordinates use X/Z.
            c, s = math.cos(obj['yaw']), math.sin(obj['yaw'])
            def project_vertex(vertex):
                x, _, z = vertex
                return (cx*100 + size*(c*sx*x + s*sz*z),
                        cz*100 + size*(-s*sx*x + c*sz*z))
            for face in mesh(model):
                gap = min(gap, triangle_distance([project_vertex(v) for v in face], point))
        results[row['name']] = dict(id=row['id'],stop_cm=point,mesh_clearance_cm=round(gap,2),
                                    passed=row['pass']=='1' and 0 < gap <= 100)
    if set(results) != {'rock_stops','stump_stops','pillar_stops'}:
        raise ValueError('Supply a full Field log containing the three stop positions')
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument('log', type=Path)
    parser.add_argument('--project', type=Path, default=root)
    parser.add_argument('--assets', type=Path, default=root.parent/'官方美术资源')
    parser.add_argument('--models', type=Path, default=root.parent/'Y3_FBX')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    result = verify(args.log, args.project, args.assets, args.models)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.write_text(text+'\n', encoding='utf-8')
    if not all(row['passed'] for row in result.values()):
        raise SystemExit(1)
