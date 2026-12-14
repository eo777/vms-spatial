"""Rebuild the Rosettes supplement from the four original photos and active toolkit geometry.

Called by publish/import_masks.py --rebuild-rosettes in the research workspace.
The fitted RGB model and all first-pass products stay out of the public toolkit.
"""
import gzip
import json
import pickle
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from import_masks import MATERIAL, STAIN, TOOLKIT, digest, page_png, stained_area, write_index

PHYSICAL = TOOLKIT / 'data/manuscript/physical'
MODEL = '9eea6bb8def564b74a965ca4a2fd9106c3f1ef95d05add0b0dd5eb21a8473b9b'
OPEN = 'yale:1006231'
SCALE = np.diag([.5, .5, 1.])  # about 7.5 px/mm in the photo frame


def write(path, array):
    options = [cv2.IMWRITE_JPEG_QUALITY, 93] if path.suffix == '.jpg' else []
    if not cv2.imwrite(str(path), array, options):
        raise IOError(path)


def rectangle(points, inside, panel):
    import rgb_classifier as rc

    # Upper outside row is folded down. The lower row turns left/right
    # around the binding. Bring the inside to the same frame as its reverse.
    corners = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
    bounds = points.min(0) + np.ptp(points, axis=0)*corners
    quad = points[((points[:, None, :]-bounds)**2).sum(2).argmin(0)]
    if inside:
        axis = 1 if panel in '246' else 0
        corners[:, axis] = 1-corners[:, axis]
    size = np.float32([rc.W, rc.H])-2*rc.MARGIN
    return cv2.getPerspectiveTransform(quad, corners*size+rc.MARGIN)


def word_mask(boxes, matrix):
    import rgb_classifier as rc

    mask = np.zeros((rc.H, rc.W), np.uint8)
    for l, t, r, b in boxes:
        rect = np.float32([[[l,t], [r,t], [r,b], [l,b]]])
        poly = cv2.perspectiveTransform(rect, matrix)[0]
        cv2.fillConvexPoly(mask, np.rint(poly).astype(np.int32), 255)
    k = 2*round(.6*rc.MM)+1
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))


def prepare(study, tmp, index):
    import rgb_classifier as rc

    atlas = json.loads((study/'page_edges/atlas.json').read_bytes())['sources']
    paths = json.loads((PHYSICAL/'index.json').read_bytes())['captures']
    words = json.load(gzip.open(TOOLKIT/'viewer/data/manuscript/words.json.gz'))
    layout = json.load(gzip.open(TOOLKIT/'viewer/data/layout.json.gz'))
    captures = {}
    for number in range(1006228, 1006232):
        sid = f'yale:{number}'
        raw = (PHYSICAL/paths[sid]).read_bytes()
        c = json.loads(gzip.decompress(raw))
        path = Path(atlas[sid]['path'])
        if digest(path.read_bytes()) != c['source_sha256']:
            raise ValueError(f'Unexpected photograph for {sid}')
        photo = cv2.imread(str(path))
        union = cv2.imread(str(PHYSICAL/c['union']['asset']), 0)
        if photo.shape[:2] != union.shape or list(union.shape[::-1]) != c['size']:
            raise ValueError(sid)
        captures[sid] = (c, path)
        index['captures'][sid] = dict(capture_sha256=digest(raw), photo_sha256=c['source_sha256'])
        for panel in c['panels']:
            part = panel['folio']
            uid = '0'+part[1:3]+'.'+part[4]+part[3]
            page = 'fRos' if sid == OPEN else part
            points = np.float32(panel['polygon_native'])
            matrix = rectangle(points, sid == OPEN, part[4])
            entry = index['pages'].setdefault(page, dict(panels=[], capture=sid))
            entry['panels'].append(uid)
            if sid == OPEN:
                view = layout['pages'][page]
                native = np.diag([c['size'][0]/view['width'], c['size'][1]/view['height'], 1.])
            else:
                native = np.array(c['registrations'][page]['matrix'])
            boxes = [box for line in words['lines'] if line['page'] == page
                     for box in words['geometry_recorded'][line['start']:line['end']] if box]
            size = (rc.W, rc.H)
            write(tmp/f'{uid}.jpg', cv2.warpPerspective(photo, matrix, size))
            write(tmp/f'{uid}_words.png', word_mask(boxes, matrix @ native))
            # Keep context beyond internal creases. Clip ownership at assembly.
            leaf = cv2.warpPerspective(union, matrix, size, flags=cv2.INTER_NEAREST)
            k = 2*round(1.5*rc.MM)+1
            inner = cv2.erode(leaf, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k,k)))
            write(tmp/f'{uid}_outline.png', np.where(leaf, np.where(inner, 1, 2), 0).astype('uint8'))
            index['sources'][uid] = dict(folio=part, native_to_panel=matrix.tolist(),
                                          boxes_sha256=digest(json.dumps(boxes).encode()))
    return captures


def label(study, tmp, index, metrics):
    import rgb_classifier as rc
    import rgb_labels
    import rgb_transfer

    data = (study/'regional_sampling/stain_track/rgb_labels/model.pkl').read_bytes()
    if digest(data) != MODEL:
        raise ValueError('Expected the fitted RGB model used for the other panels')
    model = pickle.loads(data)
    for uid in sorted(index['sources']):
        if rc.facing(uid, tmp):
            raise ValueError('Unexpected closed-book neighbour')
        mat, cond, report = rgb_labels.label(uid, tmp, model)
        for kind, values in [('material', mat), ('condition', cond)]:
            write(tmp/f'{uid}_{kind}_first.png', values)
        (tmp/f'{uid}.json').write_text(json.dumps(report))
        print(uid, 'reverse alignment', report['reverse'], flush=True)
        if uid.endswith('v'):
            pair = [rc.other_uid(uid), uid]
            rgb_transfer.leaf_job((tmp, tmp, pair, True, None))
            for face in pair:
                record = json.loads((tmp/f'{face}.json').read_bytes())
                metrics['alignment'][face] = record['reverse_check']['registration']
                index['sources'][face]['material'] = digest((tmp/f'{face}_material.png').read_bytes())


def stain(tmp, photo, material, union):
    import rgb_tide

    # A single watershed for the unfolded sheet, with no internal tile edges.
    write(tmp/'sheet.jpg', photo)
    write(tmp/'sheet_material.png', material)
    write(tmp/'sheet_outline.png', union)
    old = rgb_tide.W, rgb_tide.H
    h, w = material.shape[0]//2, material.shape[1]//2
    try:
        rgb_tide.W, rgb_tide.H = w, h
        sg, ok = rgb_tide.strength('sheet', tmp, tmp, plain=(1,))
    finally:
        rgb_tide.W, rgb_tide.H = old
    reg, line, g, lo = rgb_tide.tide(sg, ok)
    small = cv2.resize(reg.astype('float32'), (w//2,h//2), interpolation=cv2.INTER_AREA)
    write(tmp/'sheet_region.png', 255*(small > .5).astype('uint8'))
    write(tmp/'sheet_tide.png', np.where(line, np.clip(g*100, 1, 255), 0).astype('uint8'))
    return stained_area(tmp, 'sheet', {}), lo


def assemble(tmp, index, metrics, captures, out):
    out.mkdir(exist_ok=True)
    for sid, (c, path) in captures.items():
        w, h = [4*((value+7)//8) for value in c['size']]
        owner = np.zeros((h, w), np.uint8)
        material = np.zeros_like(owner)
        union = cv2.warpPerspective(cv2.imread(str(PHYSICAL/c['union']['asset']), 0),
                                    SCALE, (w,h), flags=cv2.INTER_NEAREST)
        for n, panel in enumerate(c['panels'], 1):
            poly = np.rint(np.asarray(panel['polygon_native'])*.5).astype('int32')
            cv2.fillPoly(owner, [poly], n)
        for n, panel in enumerate(c['panels'], 1):
            source = index['sources']
            uid = next(u for u in source if source[u]['folio'] == panel['folio'])
            inv = SCALE @ np.linalg.inv(source[uid]['native_to_panel'])
            plane = cv2.imread(str(tmp/f'{uid}_material.png'), 0)
            warped = cv2.warpPerspective(plane, inv, (w,h), flags=cv2.INTER_NEAREST)
            selected = (owner == n) & (union > 0)
            material[selected] = warped[selected]
        photo = cv2.warpPerspective(cv2.imread(str(path)), SCALE, (w,h), flags=cv2.INTER_LINEAR)
        stains, level = stain(tmp, photo, material, union)
        for n, panel in enumerate(c['panels'], 1):
            page = 'fRos' if sid == OPEN else panel['folio']
            entry = index['pages'][page]
            mask = (union > 0) if sid == OPEN else ((union > 0) & (owner == n))
            x,y,dx,dy = cv2.boundingRect(mask.astype('uint8'))
            left, top = max(0,x-32)//2*2, max(0,y-32)//2*2
            right, bottom = min(w,x+dx+33)//2*2, min(h,y+dy+33)//2*2
            entry['native_bounds'] = [v*2 for v in (left,top,right,bottom)]
            coverage = np.count_nonzero(material[mask])/mask.sum()
            if coverage < .99:
                raise ValueError((page, coverage))
            for key, plane, palette, step in [('classifier',material,MATERIAL,1), ('stain',stains,STAIN,2)]:
                clip = np.where(mask[::step,::step], plane, 0)
                clip = clip[top//step:bottom//step,left//step:right//step]
                data = page_png([clip], palette, False)
                (out/f'{page}_{key}.png').write_bytes(data)
                entry[key] = digest(data)
            values = stains[mask[::2,::2]]
            metrics['pages'][page] = dict(coverage=round(float(coverage),6), level=float(level),
                stain_pixels=int((values==2).sum()), boundary_pixels=int(np.isin(values,[3,4]).sum()),
                material_counts=np.bincount(material[mask], minlength=16).tolist())
            print(page, 'classified', round(coverage*100, 3), '%', flush=True)
            if sid == OPEN:
                break


def rebuild(study):
    # The original RGB study modules import one another by bare module name.
    sys.path.insert(0, str(study))
    out = study / 'rosettes_masks'
    cv2.setNumThreads(2)
    index = dict(model_sha256=MODEL, captures={}, pages={}, sources={})
    metrics = dict(alignment={}, pages={})
    with tempfile.TemporaryDirectory(prefix='rosettes-') as folder:
        tmp = Path(folder)
        captures = prepare(study, tmp, index)
        print('Prepared', len(index['sources']), 'panel faces', flush=True)
        label(study, tmp, index, metrics)
        assemble(tmp, index, metrics, captures, out)
        (out/'metrics.json').write_text(json.dumps(metrics, indent=2)+'\n')
        write_index(out, index)
