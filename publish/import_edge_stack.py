"""Package the saved exterior raster masks with their exact photo and trace versions."""
import argparse
import gzip
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image

TOOLKIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLKIT))
from vmsspatial import edge_stack as edges, physical

MANIFEST = TOOLKIT / 'vmsspatial/resources/data_manifest.json'
SOURCE = TOOLKIT.parents[1] / 'research/edge_stack_20261111/out'
PHOTO_IDS = {
    'head': '5fa43ddc7715b7e339926272bde77de076aadf3e4ab69fcc2a395fa6f8fa791f',
    'tail': '4a789f649dfc003ec1f2cc37192700f8faada479909022821d020b3fa0351e5d',
    'fore': 'dfc7c73ea388977bbb91df85ec7154fddd1890448524a2126745d7e53a6ff4b9',
}


def verify_labels(view, planes, plies, voids):
    ply, fold = planes['ply'], planes['fold']
    owner = ply | fold
    if np.any((ply != 0) & (fold != 0)) or np.any((owner != 0) & (planes['void'] != 0)):
        raise ValueError(f'{view}: overlapping leaf, fold or void')
    known = {0, 1, 125}
    q, b = np.zeros(256, 'uint8'), np.zeros(256, 'uint8')
    q[125] = 100  # back cover
    for strip in plies['strips']:
        label = strip['index'] + 1
        if label in known:
            raise ValueError(f'{view}: duplicate ply assignment {label}')
        known.add(label)
        q[label], b[label] = strip['quire'], strip['bifolium_number']
    if set(np.unique(owner)) - known or not np.array_equal(q[owner], planes['quire']) or not np.array_equal(b[owner], planes['bifolium']):
        raise ValueError(f'{view}: incorrect ply, quire or bifolium assignment')
    for key in ('ply', 'fold'):
        if np.count_nonzero(planes[key]) != plies['masks']['strip_px' if key == 'ply' else 'fold_px']:
            raise ValueError(f'{view}: changed {key} area')
    if planes['surface'].max() > 2:
        raise ValueError(f'{view}: unknown surface class')
    counts = np.bincount(planes['void'].ravel())
    actual = {i: int(n) for i, n in enumerate(counts) if i and n}
    if actual != {r['id']: r['area_px'] for r in voids['voids']}:
        raise ValueError(f'{view}: void IDs or areas differ from the saved records')


def build(source):
    dataset = physical.load(TOOLKIT / 'data/manuscript/physical')
    root = TOOLKIT / 'data' / edges.PREFIX
    files = {}
    index = dict(schema='voynich.edge-stack/1', views={}, background=0, strip_index_offset=1,
                 covers={'1': 'Front cover', '125': 'Back cover'},
                 surface={'1': 'Recessed surface', '2': 'Projecting margin'})
    for view, image_id in edges.VIEWS.items():
        trace = dataset.index['exterior'][view]
        if json.loads((source / f'{view}_lines.json').read_bytes()) != physical.read_object(dataset.root, trace):
            raise ValueError(f'{view}: saved lines differ from the active toolkit trace')
        tables, planes, assets = {}, {}, {}
        for kind in edges.TABLES + edges.MASKS:
            name = edges.filename(view, kind)
            if kind in edges.TABLES:
                original = (source / name[:-3]).read_bytes()
                tables[kind] = json.loads(original)
                if tables[kind]['view'] != view:
                    raise ValueError(name)
                data = gzip.compress(original, mtime=0)
            else:
                data = (source / name).read_bytes()
                with Image.open(source / name) as im:
                    if list(im.size) != tables['plies']['image_size']:
                        raise ValueError(f'{name}: incorrect dimensions')
                    planes[kind] = np.asarray(im)
            files[name] = data
            assets[kind] = dict(path=name, sha256=physical.digest(data))
            if kind in edges.MASKS:
                assets[kind].update(bits=16 if kind == 'void' else 8, pixels=int(np.count_nonzero(planes[kind])))
        plies = tables['plies']
        if plies['image_id'] != image_id:
            raise ValueError(f'{view}: wrong source photograph')
        verify_labels(view, planes, plies, tables['voids'])
        index['views'][view] = dict(image_id=image_id, photo_sha256=PHOTO_IDS[view],
            photo=f'https://collections.library.yale.edu/iiif/2/{image_id}/full/full/0/default.jpg',
            size=plies['image_size'], orientation=plies['orientation'], trace=trace, files=assets)
        print(view, len(plies['strips']), 'strip records,', len(tables['voids']['voids']), 'voids')
    files['index.json'] = physical.json_bytes(index) + b'\n'
    registry = json.loads(MANIFEST.read_bytes())
    registry['files'] = [f for f in registry['files'] if not f['key'].startswith(edges.PREFIX)]
    for name, data in sorted(files.items()):
        key = edges.PREFIX + name
        physical.write_atomic(root / name, data)
        registry['files'].append(dict(key=key, group='manuscript', optional=False, bytes=len(data),
            sha256=physical.digest(data), workspace='apps/spatial_toolkit/data/' + key,
            url='https://eo777.github.io/vms-spatial/data/' + key))
    edges.inventory(root, dataset.index['exterior'])
    physical.write_atomic(MANIFEST, (json.dumps(registry, indent=2, ensure_ascii=False)+'\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE, help='saved edge_stack out directory')
    build(parser.parse_args().source)
