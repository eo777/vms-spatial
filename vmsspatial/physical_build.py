"""Plan and rebuild physical atlas products from a versioned mask or trace revision."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

import numpy as np

from . import physical as ph


def producers():
    from . import physical_model
    return {key: ph.digest(Path(file).read_text(encoding='utf-8').encode())
            for key, file in [('captures', __file__), ('surfaces', physical_model.__file__)]}


def decode(raw):
    import cv2
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim != 2 or img.dtype != np.uint8 or np.any((img != 0) & (img != 255)):
        raise ValueError('Expected a single-channel 0/255 envelope PNG')
    return img


def encode(root, image):
    import cv2
    ok, data = cv2.imencode('.png', image)
    if not ok:
        raise ValueError('Could not encode mask')
    return ph.put(root, data.tobytes(), 'png')


def measure_capture(root, cap):
    """Distances in the named photograph, sampled only at recorded feature points."""
    for obs in cap['damage']:
        obs.pop('edge_samples', None)
    for component in cap['components']:
        marks = [r for r in cap['damage'] if r['folio'] == component['folio'] and r['paths']]
        if not marks:
            continue
        masks = component['masks']
        mask = decode(ph.read_object(root, masks['envelope_mask']['asset']))
        uncertain = masks.get('boundary_uncertainty_mask')
        band = decode(ph.read_object(root, uncertain['asset'])) if uncertain else None
        verso = component['folio'].endswith('v')
        for mark in marks:
            values = []
            for line in mark['paths']:
                samples = []
                for xy in line:
                    x, y = np.rint(xy).astype(int)
                    if not (0 <= x < mask.shape[1] and 0 <= y < mask.shape[0] and mask[y, x]):
                        samples.append(None)
                        continue
                    cols = np.flatnonzero(mask[y])
                    outer = cols[0] if verso else cols[-1]
                    foot = np.flatnonzero(mask[:, x])[-1]
                    samples.append([None if band is not None and band[y, outer] else int(abs(x-outer)),
                                    None if band is not None and band[foot, x] else int(foot-y)])
                values.append(samples)
            mark['edge_samples'] = dict(component=component['id'], envelope=masks['envelope_mask']['asset'],
                                        axes=['from_outer_px', 'above_foot_px'], values=values)


def commit_index(root, index, before):
    """Immutable objects become visible together through a compare-and-swap of the index."""
    ph.inventory(root, index)
    root.mkdir(parents=True, exist_ok=True)
    lock = root/'index.lock'
    with lock.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        path = root/'index.json'
        if (path.read_bytes() if path.exists() else None) != before:
            raise ValueError('Concurrent physical release changed. Retry against its index.')
        data = ph.json_bytes(index) + b'\n'
        if data != before:
            ph.write_atomic(path, data)


def ring_edges(mask, previous):
    """Assign the single raster perimeter to the four original side endpoints, preserving direction."""
    import cv2
    curves, _ = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if len(curves) != 1 or len(curves[0]) < 4:
        raise ValueError('Expected one connected envelope without holes per component')
    curve = curves[0][:, 0, :]
    source = {name:np.asarray(rec['points_native']) for name, rec in previous.items()}
    indexes = {}
    for path in source.values():
        for pt in (path[0], path[-1]):
            indexes[tuple(pt)] = int(np.argmin(np.sum((curve-pt)**2, axis=1)))
    corners = sorted(set(indexes.values()))
    if len(corners) != 4:
        raise ValueError('Cannot reconcile the four original corners; supply reviewed edges')
    result = {}
    for name, path in source.items():
        a, b = indexes[tuple(path[0])], indexes[tuple(path[-1])]
        if corners[(corners.index(a)+1) % 4] == b:
            pts = curve[(np.arange((b-a) % len(curve)+1)+a) % len(curve)]
        elif corners[(corners.index(b)+1) % 4] == a:
            pts = curve[(a-np.arange((a-b) % len(curve)+1)) % len(curve)]
        else:
            raise ValueError('Corner order changed; supply reviewed edges')
        old = previous[name]
        record = dict(old, points_native=pts.tolist(), status=old['status'] if old['status'] in ('modeled','occluded') else 'provisional',
                      reason='Reconciled by nearest prior corners on a revised binary mask.')
        for key, value in old.items():
            if key == 'uncertain_spans' or key == 'role_spans':
                spans = []
                for span in value:
                    lo, hi = sorted(int(np.argmin(np.sum((pts-path[span[key2]])**2, axis=1))) for key2 in ('start','end'))
                    if lo == hi:
                        if key == 'role_spans':
                            raise ValueError('Boundary role collapsed; supply reviewed edges')
                        lo, hi = max(0, lo-1), min(len(pts)-1, hi+1)
                    if key == 'uncertain_spans' and spans and spans[-1]['end'] > lo:
                        spans[-1]['end'] = max(hi, spans[-1]['end'])
                        continue
                    spans.append(dict(span, start=lo, end=hi))
                record[key] = spans
        result[name] = record
    return result


def validate_edges(edges, mask):
    import cv2
    from collections import Counter
    if set(edges) != {'top', 'outer', 'bottom', 'fold'}:
        raise ValueError('A component needs four named sides')
    paths = []
    for side in edges.values():
        points = np.asarray(side['points_native'], dtype=float)
        if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 2 or
                not np.isfinite(points).all() or (points < 0).any() or (points > mask.shape[::-1]).any()):
            raise ValueError('Invalid side geometry')
        paths.append(points)
        if not side.get('reason') or side.get('status') not in ('reviewed','provisional','occluded','modeled'):
            raise ValueError('Each revised side needs a reason and a valid status')
        for span in side.get('uncertain_spans', []) + side.get('role_spans', []):
            if not 0 <= span['start'] < span['end'] < len(points):
                raise ValueError('Invalid side interval')
    counts = Counter(tuple(pt) for path in paths for pt in (path[0],path[-1]))
    if len(counts) != 4 or set(counts.values()) != {2}:
        raise ValueError('Sides must meet at four corners')
    ordered = [paths.pop()]
    while paths:
        for i, path in enumerate(paths):
            if np.array_equal(ordered[-1][-1], path[0]) or np.array_equal(ordered[-1][-1], path[-1]):
                ordered.append(path if np.array_equal(ordered[-1][-1], path[0]) else path[::-1])
                paths.pop(i)
                break
        else:
            raise ValueError('Sides do not form a connected perimeter')
    filled = np.zeros_like(mask)
    ring = np.concatenate([p[:-1] for p in ordered] + [ordered[0][:1]])
    cv2.fillPoly(filled, [np.rint(ring).astype(np.int32)], 255)
    if not np.array_equal(filled, mask):
        raise ValueError('Named sides do not rasterize to the supplied envelope')
    return ring.tolist()


def revise_mask(root, cap, change, folder, index):
    import cv2
    component = next(c for c in cap['components'] if c['id'] == change['component_id'])
    masks = component['masks']
    native = masks['envelope_mask']
    raw = (folder/change['mask']).read_bytes()
    if not raw.startswith(b'\x89PNG\r\n\x1a\n') or ph.digest(raw) != change['new_sha256']:
        raise ValueError('Replacement mask bytes changed since planning')
    mask = decode(raw)
    if list(mask.shape[::-1]) != cap['size']:
        raise ValueError('Replacement mask has wrong native dimensions')
    if 'edges' in change:
        edges = json.loads((folder/change['edges']).read_bytes())
    else:
        edges = ring_edges(mask, component['edges'])
    ring = validate_edges(edges, mask)
    component.update(edges=edges, revised=True, status='provisional')
    component['ring'] = ring
    component['revision'] = dict(source_sha256=cap['source_sha256'], parent_sha256=change['parent_sha256'],
                                 mask_sha256=change['new_sha256'])
    old_masks = {name: val['asset'] for name,val in masks.items()}
    native['asset'] = ph.put(root, raw, 'png')
    panel = masks.get('panel_envelope')
    if panel:
        transform = np.asarray(panel['matrix_source_to_panel'])
        raster = cv2.warpPerspective(mask, transform, tuple(panel['size']), flags=cv2.INTER_NEAREST)
        panel['asset'] = encode(root, raster)
    if 'edges' in change:
        bands = []
        for side in edges.values():
            polygons = side.get('uncertainty_bands_native') or ([side['uncertainty_band_native']] if side.get('uncertainty_band_native') else [])
            bands.extend(np.asarray(p['points'], float) for p in polygons)
        for role, frame in [('boundary_uncertainty_mask', native), ('panel_boundary_uncertainty_mask', panel)]:
            if frame is None:
                continue
            if not bands:
                masks.pop(role, None)
                continue
            out = np.zeros(frame['size'][::-1], np.uint8)
            for polygon in bands:
                if role.startswith('panel'):
                    polygon = cv2.perspectiveTransform(polygon[None], np.array(panel['matrix_source_to_panel']))[0]
                cv2.fillPoly(out, [np.rint(polygon).astype(np.int32)], 255)
            masks[role] = dict(asset=encode(root, out), size=frame['size'], meaning='Uncertain boundary pixels')
    if cap.get('union'):
        union = np.zeros_like(mask)
        for c in cap['components']:
            union |= decode(ph.read_object(root, c['masks']['envelope_mask']['asset']))
        cap['union']['asset'] = encode(root, union)
    for obs in cap['observed']:
        if obs['component'] == component['id']:
            obs.update(needs_review=True, support_review='recheck after mask revision')
    # The source receipt maps original study filenames to their current release assets.
    for key, ref in list(index['mask_paths'].items()):
        for role, old in old_masks.items():
            if ref == old and key == component.get('mask_keys', {}).get(role):
                index.setdefault('original_masks', {}).setdefault(key, ref)
                if role in masks:
                    index['mask_paths'][key] = masks[role]['asset']
                else:
                    del index['mask_paths'][key]
    if cap.get('union_key'):
        key = cap['union_key']
        index.setdefault('original_masks', {}).setdefault(key, index['mask_paths'][key])
        index['mask_paths'][cap['union_key']] = cap['union']['asset']
    measure_capture(root, cap)


def plan(data, recipe, folder):
    if recipe.get('schema', 1) != 1 or set(recipe) - {'schema','masks','traces','support','model'}:
        raise ValueError('Unknown revision schema or input field')
    changes, affected, donors = [], set(), set()
    used = set()
    for edit in recipe.get('masks', []):
        cap = data.capture(edit['source_id'])
        if cap['source_sha256'] != edit['source_sha256']:
            raise ValueError('Revision belongs to another photograph')
        matches = [c for c in cap['components'] if c['id'] == edit['component_id']]
        if len(matches) != 1 or matches[0]['id'] in used:
            raise ValueError('Unknown or duplicate component in revision')
        c = matches[0]
        used.add(c['id'])
        current = Path(c['masks']['envelope_mask']['asset']).name.split('.')[0]
        sha = ph.digest((folder/edit['mask']).read_bytes())
        unchanged_edges = not edit.get('edges') or json.loads((folder/edit['edges']).read_bytes()) == c['edges']
        if sha == current and unchanged_edges:
            continue
        if current != edit['parent_sha256']:
            raise ValueError('Revision supersedes another envelope: ' + c['id'])
        changes.append(dict(edit, new_sha256=sha))
        affected.add(cap['source_id'])
        donors.add(cap['source_id'])
    reviews = {}
    if donors:
        for sid in data.index['captures']:
            ids = [r['id'] for r in data.capture(sid)['damage'] if donors.intersection(r.get('depends_on', []))]
            if ids:
                reviews[sid] = ids
    for edit in recipe.get('support', []):
        cap = data.capture(edit['source_id'])
        if edit['parent_capture'] != data.index['captures'][edit['source_id']] or edit['status'] not in ('provisional','reviewed','withdrawn'):
            raise ValueError('Stale or invalid support decision')
        if not any(o['id'] == edit['id'] for o in cap['observed']):
            raise ValueError('Unknown observed span ' + edit['id'])
        affected.add(edit['source_id'])
    traces, leaves = {}, set()
    for edit in recipe.get('traces', []):
        view = edit['view']
        if view in traces:
            raise ValueError('Duplicate trace view')
        prior = data.index['exterior'][view]
        old = ph.read_object(data.root, prior)
        new = json.loads((folder/edit['file']).read_bytes())
        if new == old:
            continue
        if prior != edit['parent'] or new['view'] != view:
            raise ValueError('Stale or misidentified trace revision')
        traces[view] = new
        def by_leaf(source):
            rows = [line for line in source['lines'] if 'f1 to f66' in line['block']][:-1]
            return {line['in_front_of']:line for line in rows}
        a, b = by_leaf(old), by_leaf(new)
        leaves.update(k for k in data.index['surfaces'] if a.get(k) != b.get(k))
    model = recipe.get('model')
    if model:
        previous = ph.read_object(data.root, data.index['model_recipe'])
        if model['parent'] != data.index['model_recipe'] or set(model) - {'parent','dimensions','settings'}:
            raise ValueError('Stale or invalid model calibration')
        for leaf, pair in model.get('dimensions', {}).items():
            if leaf not in previous['dimensions'] or len(pair) != 2 or not all(np.isfinite(x) and x > 0 for x in pair):
                raise ValueError('Invalid per-leaf dimensions')
            if pair != previous['dimensions'][leaf]:
                leaves.add(leaf)
        for key, value in model.get('settings', {}).items():
            if key not in previous['settings']:
                raise ValueError('Unknown model setting ' + key)
            if value != previous['settings'][key]:
                leaves.update(data.index['surfaces'])
    code = producers()
    changed_code = {k for k in code if data.index.get('producers', {}).get(k) != code[k]}
    if 'captures' in changed_code:
        affected.update(data.index['captures'])
    if 'surfaces' in changed_code:
        leaves.update(data.index['surfaces'])
    return dict(masks=changes, captures=sorted(affected | set(reviews)), contact_reviews=reviews,
                profiles=sorted({c['component_id'] for c in changes} |
                                {s['component'] for e in recipe.get('support', [])
                                 for s in data.capture(e['source_id'])['observed'] if s['id'] == e['id']}),
                surfaces=sorted(leaves), changed_producers=sorted(changed_code),
                exterior_views=sorted(traces)), traces


def build(data, recipe, folder, destination, full=False):
    from .physical_model import rebuild
    root = Path(destination)
    before = (root/'index.json').read_bytes() if (root/'index.json').exists() else None
    if before and json.loads(before) != data.index:
        raise ValueError('Destination contains another revision. Use it as --base or choose an empty destination.')
    work, traces = plan(data, recipe, folder)
    if root.resolve() != data.root.resolve():
        for ref in ph.inventory(data.root, data.index):
            ph.write_atomic(root/ref, (data.root/ref).read_bytes())
    index = deepcopy(data.index)
    index['revised_sources'] = sorted(set(index.get('revised_sources', [])) |
                                      {e['source_id'] for e in [*work['masks'], *recipe.get('support', [])]})
    if not index['revised_sources']:
        del index['revised_sources']
    for sid in (index['captures'] if full else work['captures']):
        cap = data.capture(sid)
        for edit in work['masks']:
            if edit['source_id'] == sid:
                revise_mask(root, cap, edit, folder, index)
        for edit in recipe.get('support', []):
            if edit['source_id'] == sid:
                obs = next(o for o in cap['observed'] if o['id'] == edit['id'])
                obs.update(status=edit['status'], needs_review=False, support_review=edit.get('reason', 'Revised assessment'))
                cap['support_revised'] = True
        for obs in cap['damage']:
            if obs.get('id') in work['contact_reviews'].get(sid, []):
                obs['support_review'] = 'recheck after mask revision'
        if full or 'captures' in work['changed_producers']:
            measure_capture(root, cap)
        index['captures'][sid] = ph.put(root, cap)
    for view, records in traces.items():
        index['exterior'][view] = ph.put(root, records)
    if traces or recipe.get('model'):
        index['model_revised'] = True
    inputs = ph.read_object(root, index['model_recipe'])
    if recipe.get('model'):
        for field in ('settings', 'dimensions'):
            inputs[field].update(recipe['model'].get(field, {}))
        index['model_recipe'] = ph.put(root, inputs)
    if full or work['surfaces']:
        by_view = {}
        for view, ref in index['exterior'].items():
            rows = [r for r in ph.read_object(root, ref)['lines'] if 'f1 to f66' in r['block']][:-1]
            by_view[view] = {r['in_front_of']:r for r in rows}
        for leaf in (index['surfaces'] if full else work['surfaces']):
            lines = {view:rows[leaf] for view,rows in by_view.items()}
            model = rebuild(leaf, lines, inputs['dimensions'][leaf], inputs['settings'])
            index['surfaces'][leaf] = ph.put(root, model)
    if work['masks'] or recipe.get('support'):
        from . import cut_profiles, foldout_geometry, page_edges
        candidate = ph.PhysicalData(root, index)
        atlas = page_edges.load(physical_data=candidate)
        cut_profiles.load(physical_data=candidate, atlas=atlas)
        foldout_geometry.load(physical_data=candidate, atlas=atlas)
    index['producers'] = producers()
    if index != data.index:
        index.setdefault('base_release', ph.digest(ph.json_bytes(data.index) + b'\n'))
    commit_index(root, index, before)
    return work


def configure(parser):
    parser.add_argument('action', choices=('plan','build','check'))
    parser.add_argument('--inputs', type=Path, help='JSON revision, paths relative to this file')
    parser.add_argument('--mask', type=Path, help='replacement native envelope PNG for one folio')
    parser.add_argument('--folio', help='folio for --mask')
    parser.add_argument('--source-id', help='disambiguate the photograph for --mask')
    parser.add_argument('--component-id', help='disambiguate the surface for --mask')
    parser.add_argument('--base', type=Path, help='physical release to revise (default: toolkit data)')
    parser.add_argument('--out', type=Path, help='destination physical directory (default: base)')
    parser.add_argument('--full', action='store_true', help='recompute all locator samples and leaf surfaces')


def run(args):
    data = ph.load(args.out if args.action == 'check' and args.out else args.base)
    if args.action == 'check':
        files = ph.inventory(data.root, data.index)
        print(f"Verified {len(files)} assets in {data.root}")
        return 0
    recipe = json.loads(args.inputs.read_bytes()) if args.inputs else {}
    folder = args.inputs.resolve().parent if args.inputs else Path.cwd()
    if args.mask or args.folio:
        if not (args.mask and args.folio) or args.inputs:
            raise ValueError('Supply both --folio and --mask, or one --inputs revision')
        old = data.mask(args.folio, source_id=args.source_id, component_id=args.component_id)
        recipe = dict(masks=[dict(source_id=old['source_id'], source_sha256=old['source_sha256'],
                                  component_id=old['component_id'], parent_sha256=old['path'].stem,
                                  mask=str(args.mask.resolve()))])
    if args.action == 'plan':
        work, _ = plan(data, recipe, folder)
    else:
        work = build(data, recipe, folder, args.out or data.root, args.full)
    print(json.dumps(work, indent=2))
    return 0
