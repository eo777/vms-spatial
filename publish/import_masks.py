"""Package the saved RGB panel classifications, stained areas and Herbal artwork.

Run from the research workspace, or pass --study <msi_parchment>. Importing
saved products needs no model or original photos. --rebuild-rosettes also
runs the trusted RGB study on the four original photos before importing.
"""
import argparse
import gzip
import hashlib
import io
import json
import re
from pathlib import Path, PureWindowsPath

import numpy as np
from PIL import Image

TOOLKIT = Path(__file__).resolve().parents[1]
STUDY = TOOLKIT.parents[1] / 'research/bifolium_drift_20261030/msi_parchment'
DEST = TOOLKIT / 'data/manuscript'

# The RGB audit's palette, in final material-code order. Use a light neutral
# for the margin so the outline remains visible with either viewer theme.
MATERIAL = [
    ('Outside', 'd4d5d2'), ('Parchment', 'e4ecec'), ('Text ink', '282828'),
    ('Drawing ink', '3c5a82'), ('Green paint', '3caa46'), ('Blue paint', '2878d2'),
    ('Red or brown paint', 'c83c32'), ('Yellow or ochre paint', 'ebc83c'),
    ('Other paint', '969696'), ('Show-through', 'e178e1'), ('Possible transfer', 'ff9600'),
    ('Page edge', 'aabebe'), ('Blot or stain', '6e461e'), ('Holding strip', '78c8ff'),
    ('Hole, repair or other material', 'ff7878'), ('Unexplained tint', 'c8aac8'),
]
STAIN = [
    ('Outside', 'd4d5d2'), ('Page', 'faf9f5'), ('Stained area', 'e9a393'),
    ('Gradual boundary', 'ffc800'), ('Sharp boundary', 'ee2519'),
    ('Unassessed', 'a4a4a4'),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def store(root, folder, data, extension='png'):
    checksum = digest(data)
    path = root / folder / (checksum + '.' + extension)
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists() or digest(path.read_bytes()) != checksum:
        path.write_bytes(data)
    return dict(path=path.relative_to(root).as_posix(), sha256=checksum)


def write_index(root, index):
    content = json.dumps(index, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    temporary = root / 'index.json.tmp'
    temporary.write_bytes((content + '\n').encode())
    temporary.replace(root / 'index.json')


def card_preview(cutout):
    with Image.open(io.BytesIO(cutout)) as image:
        image.thumbnail((380, 480), Image.Resampling.LANCZOS)
        stream = io.BytesIO()
        image.save(stream, 'WEBP', quality=88)
        return stream.getvalue()


def card_orders(assets):
    layout = json.loads(gzip.decompress((TOOLKIT / 'viewer/data/layout.json.gz').read_bytes()))
    nodes = {node['id']: node['pages'] for node in layout['nodes']}
    orders = dict(manuscript=[p for p in layout['folio_pages'] if p in assets],
                  golf=[p for node in layout['orders']['path1'] for p in nodes[node] if p in assets])
    for name, pages in orders.items():
        if sorted(pages) != sorted(assets):
            raise ValueError(f'Incomplete or duplicate illustrations in {name} order')
    return orders


def illustrations(study):
    original = study / 'illustration_masks'
    root = DEST / 'illustration_masks'
    data = json.loads((original / 'index.json').read_bytes())
    # Export the portable fields only. Historical construction logs contain
    # machine-local paths and refer to files outside the public collection.
    index = {key: data[key] for key in ('schema', 'scope', 'faces', 'coordinate_convention')}
    index['assets'] = {}
    for name, record in data['assets'].items():
        item = {key: record[key] for key in ('id', 'folio', 'panel', 'panels_on_face', 'quire',
                'bifolium', 'section', 'status', 'source', 'metrics')}
        photo = item['source']
        photo['path'] = PureWindowsPath(photo['path']).name
        item['panel_id'] = record['classification']['panel_id']
        for key in ('mask', 'outlines', 'cutout'):
            asset = record[key]
            path = (original / asset['path']).resolve()
            if not path.is_relative_to(original.resolve()):
                raise ValueError(f'{name}: invalid {key} path')
            content = path.read_bytes()
            if digest(content) != asset['sha256']:
                raise ValueError(f'{name}: {key} disagrees with the reviewed catalogue')
            extension = 'json.gz' if key == 'outlines' else 'png'
            item[key] = {**asset, **store(root, key, content, extension)}
            if key == 'cutout':
                item['preview'] = store(root, 'preview', card_preview(content), 'webp')
        index['assets'][name] = item
    panels = [panel for members in index['faces'].values() for panel in members]
    if sorted(panels) != sorted(index['assets']) or len(panels) != index['scope']['panels']:
        raise ValueError('Incomplete illustration catalogue')
    index['orders'] = card_orders(index['assets'])
    write_index(root, index)
    print(f'{len(panels)} Herbal panels')


def panel_ids():
    sheets = json.loads((TOOLKIT / 'vmsspatial/resources/sheets.json').read_bytes())
    layout = json.loads(gzip.decompress((TOOLKIT / 'viewer/data/layout.json.gz').read_bytes()))
    foldouts = {page: numbers for sheet in sheets['sheets'].values()
                for leaf in sheet.get('leaves', {}).values()
                for page, numbers in leaf.get('pages', {}).items()}
    for page in layout['pages']:
        match = re.fullmatch(r'f(\d+)([rv])(\d*)', page)
        if not match:
            continue
        leaf, side, part = match.groups()
        numbers = foldouts.get(page, [int(part or 1)])
        yield page, [f'{int(leaf):03d}.{number}{side}' for number in numbers]


def read_plane(labels, uid, kind, sources):
    data = (labels / f'{uid}_{kind}.png').read_bytes()
    sources[kind] = digest(data)
    with Image.open(io.BytesIO(data)) as image:
        if image.mode != 'L':
            raise ValueError(f'{uid}: expected a single-channel {kind} map')
        return np.asarray(image)


def stained_area(labels, uid, sources):
    # Replicate rgb_view.py's nearest neighbour region and 2x2 tide-line
    # dilation. Keep the old outline in the frame in which it was sampled.
    region = read_plane(labels, uid, 'region', sources)
    tide = read_plane(labels, uid, 'tide', sources)
    outline = read_plane(labels, uid, 'outline', sources)
    height, width = tide.shape
    if region.shape != (height//2, width//2) or outline.shape != (2*height, 2*width):
        raise ValueError(f'{uid}: inconsistent stain and outline grids')
    padded = np.pad(tide, ((1, 0), (1, 0)))
    line = np.maximum.reduce([padded[y:y+height, x:x+width] for x in (0, 1) for y in (0, 1)])
    pixels = np.where(region.repeat(2, axis=0).repeat(2, axis=1) > 0, 2, 1).astype('uint8')
    pixels[line > 0] = 3
    pixels[line >= 15] = 4
    pixels[outline[::2, ::2] == 0] = 0
    return pixels


def page_png(panels, palette, verso):
    # f101 has two classifier panels per atlas face. Keep a visible divider
    # between their separate frames. The outer panel has no stain measurement.
    shape = next(p.shape for p in panels if p is not None)
    parts = []
    for panel in panels:
        if parts:
            parts.append(np.zeros((shape[0], 8), dtype='uint8'))
        if panel is None:
            panel = np.full(shape, 5, dtype='uint8')
            panel[np.indices(shape).sum(axis=0) % 16 < 5] = 0
        parts.append(panel)
    pixels = np.hstack(parts)
    if verso:
        pixels = pixels[:, ::-1]
    if pixels.max() >= len(palette):
        raise ValueError('Unknown mask code')
    image = Image.fromarray(pixels)
    image.putpalette(b''.join(bytes.fromhex(colour) for _, colour in palette))
    stream = io.BytesIO()
    image.save(stream, format='PNG', bits=4)
    return stream.getvalue()


def add_rosettes(study, root, index):
    folder = study / 'rosettes_masks'
    data = json.loads((folder / 'index.json').read_bytes())
    physical = DEST / 'physical'
    paths = json.loads((physical / 'index.json').read_bytes())['captures']
    for sid, capture in data['captures'].items():
        if digest((physical / paths[sid]).read_bytes()) != capture['capture_sha256']:
            raise ValueError(f'{sid}: geometry changed. Run import_masks.py --rebuild-rosettes.')
    for page, entry in data['pages'].items():
        if page in index['pages'] or not re.fullmatch(r'f(?:Ros|85r[12]|86v[3456])', page):
            raise ValueError(f'Unexpected Rosettes page {page}')
        for key in ('classifier', 'stain'):
            content = (folder / f'{page}_{key}.png').read_bytes()
            if digest(content) != entry[key]:
                raise ValueError(f'{page}: unexpected {key} mask')
            entry[key] = store(root, key, content)
        index['pages'][page] = entry
    index['sources'].update(data['sources'])
    index['rosettes'] = dict(model_sha256=data['model_sha256'], captures=data['captures'])


def atlas_masks(study):
    labels = study / 'regional_sampling/stain_track/rgb_labels/labels'
    root = DEST / 'atlas_masks'
    index = dict(schema='voynich.atlas-masks/1', palettes=dict(classifier=MATERIAL, stain=STAIN),
                 pages={}, sources={})
    inventory = json.loads((labels / 'words_report.json').read_bytes())['panels']
    for page, uids in panel_ids():
        if not any(uid in inventory for uid in uids):
            continue
        material, stains = [], []
        for uid in uids:
            sources = {}
            material.append(read_plane(labels, uid, 'material', sources))
            # The stain study sampled first panels only.
            stains.append(stained_area(labels, uid, sources) if uid[4] == '1' else None)
            index['sources'][uid] = sources
        entry = dict(panels=uids)
        for key, images, palette in [('classifier', material, MATERIAL), ('stain', stains, STAIN)]:
            if any(p is not None for p in images):
                entry[key] = store(root, key, page_png(images, palette, uids[0].endswith('v')))
        index['pages'][page] = entry
    if set(index['sources']) != set(inventory):
        raise ValueError('Atlas mapping omitted classifier panels: ' + str(set(inventory) - index['sources'].keys()))
    add_rosettes(study, root, index)
    write_index(root, index)
    print(f"{len(index['sources'])} classified panels, {len(index['pages'])} atlas pages, "
          f"{sum('stain' in row for row in index['pages'].values())} stain maps")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study', type=Path, default=STUDY)
    parser.add_argument('--rebuild-rosettes', action='store_true',
                        help='run the local RGB study on f85 and f86 with the current geometry')
    args = parser.parse_args()
    if args.rebuild_rosettes:
        import os
        os.environ.setdefault('OMP_NUM_THREADS', '8')
        from rosettes_masks import rebuild
        rebuild(args.study.resolve())
    atlas_masks(args.study)
    illustrations(args.study)
