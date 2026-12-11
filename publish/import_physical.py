"""Import the saved workspace studies into a portable physical-data release."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys

import numpy as np

TOOLKIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLKIT))
from vmsspatial import physical as ph
from vmsspatial.physical_build import measure_capture, commit_index
from vmsspatial.physical_model import rebuild


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == '.gz' else raw)


def portable(value):
    if isinstance(value, dict):
        return {k: portable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [portable(v) for v in value]
    if isinstance(value, str) and re.match(r'^[A-Za-z]:[\\/]|^/(Users|home)/', value):
        parts = value.replace('\\', '/').split('/')
        for marker in ('research', 'apps', 'AppData'):
            if marker in parts:
                idx = parts.index(marker)
                if marker == 'AppData':
                    return 'cache/' + '/'.join(parts[idx+2:])
                return '/'.join(parts[idx:])
        return 'source/' + parts[-1]
    return value


def inverse(matrix, points):
    m = np.linalg.inv(matrix)
    q = np.column_stack((points, np.ones(len(points)))) @ m.T
    return (q[:, :2] / q[:, 2:]).round(5).tolist()


def damage_records(track, pages, captures, by_face, provenance):
    def study(path):
        provenance[path.name + '/' + path.parent.name] = ph.digest(path.read_bytes())
        return read(path)

    def append(cap, folio, family, status, note, paths=None, kind='face', **attrs):
        cap['damage'].append(dict(folio=folio, family=family, status=status, note=note,
                                  kind=kind, paths=paths or [], **attrs))

    bottom = study(track/'split_quire_20261112/golf_face_damage/face_matrix.json')
    for row in bottom['rows']:
        for face in row['faces'].values():
            if not face.get('source_id'):
                continue
            cap = captures[face['source_id']]
            if cap['source_sha256'] != face['source_sha256']:
                raise ValueError('Lower-region photograph changed')
            loc = face.get('locator_fixed')
            points, kind = ([loc], 'locator') if loc else ([], 'face')
            if loc and len(loc) == 4:
                x, y, xx, yy = loc
                points, kind = [[x,y],[xx,y],[xx,yy],[x,yy],[x,y]], 'window'
            coords = [inverse(face['native_to_fixed'], points)] if points else []
            append(cap, face['folio'], 'Lower-region crease', face['status'], face['note'], coords,
                   kind, evidence='lower-region face matrix')

    for face in study(track/'fore_edge_crease_20261113/findings.json')['faces']:
        cap = by_face[face['folio']]
        if cap['source_sha256'] != face['source_sha256']:
            raise ValueError('Fore-edge photograph changed')
        pt = face.get('marker_native')
        append(cap, face['folio'], 'Fore-edge crease', face['status'], face['note'],
               [[pt]] if pt else [], 'locator' if pt else 'face', evidence='fore-edge findings')

    head = study(track/'head_crease_20261114/sources.json')['crop_comparison']
    for panel in head['panels']:
        cap = by_face[panel['folio']]
        if cap['source_sha256'] != panel['source_sha256']:
            raise ValueError('Head photograph changed')
        mark = panel['mark_binding_coordinates']
        pixels = (np.array(mark['band']) / panel['binding_pixels_per_mm'] - head['mm_box'][:2]) * head['pixels_per_mm']
        polygon = inverse(panel['native_to_crop'], pixels)
        append(cap, panel['folio'], 'Head crease region', 'candidate', mark['status'],
               [polygon + polygon[:1]], 'window', evidence='head crease review')

    marks = study(track/'wrinkles/user_wrinkle_marks.json')
    traces = study(track/'wrinkles/wrinkle_lines.json')['lines']
    for panel_id, record in marks.items():
        folio = 'f' + str(int(panel_id[:3])) + panel_id[-1]
        cap = by_face[folio]
        panel = cap['components'][0]['masks']['panel_envelope']
        if panel['panel_id'] != panel_id:
            raise ValueError('Wrinkle annotation panel mismatch')
        matrix = panel['matrix_source_to_panel']
        append(cap, folio, 'Wrinkle review region', 'user locator', 'Original marked review region.',
               [inverse(matrix, record['panel_px'])], 'window', evidence='user wrinkle marks')
        trace = traces[folio]
        # The saved study gives sampled positions in the 7.5 px/mm panel, 120 px margin.
        samples = sorted(((float(y), x) for y, x in trace['at_mm_from_fold_side'].items()), reverse=True)
        coords = [[120+x*7.5, panel['size'][1]-120-y*7.5] for y, x in samples]
        append(cap, folio, 'Wrinkle trace samples', 'sampled trace', trace['white_line'],
               [inverse(matrix, coords)], 'samples', evidence='wrinkle line samples')

    contacts = study(pages/'contact_marks.json')
    for sid, record in contacts['pages'].items():
        cap = captures[sid]
        for mark in record['marks']:
            geom = mark['geometry']
            paths = geom.get('polylines_native') or ([geom['polyline_native']] if geom.get('polyline_native') else [])
            if not paths:
                continue
            if record['source_sha256'] != cap['source_sha256']:
                raise ValueError('Contact photograph changed')
            donors = [record.get('projections', {}).get(s.get('projection_id'), s).get('source_id')
                      for s in mark.get('suspected_sources', [])]
            append(cap, cap['components'][0]['folio'], 'Margin mark', mark['status'], mark['label'],
                   paths, 'polyline', id=mark['id'], depends_on=sorted({sid, *filter(None, donors)}),
                   evidence='outline-guided contact review')


def import_model(closed, atlas, leaf_table, root, index):
    out = closed/'out'
    edges = read(out/'leaf_edges.json')
    surfaces = read(out/'leaf_surfaces.json')
    saved = {r['leaf']: r for r in surfaces['leaves']}
    anchors = read(closed/'anchors.json')
    settings = dict(edges['frame'], grid_mm=surfaces['grid_mm'], spine_fold_u=anchors['spine_fold_u'],
                    head_image_height=atlas['sources']['yale:11868207']['native_size'][1])
    lines = {}
    index['exterior'] = {}
    for view in ('head', 'tail', 'fore'):
        source = read(out/(view+'_lines.json'))
        index['exterior'][view] = ph.put(root, source)
        rows = [r for r in source['lines'] if 'f1 to f66' in r['block']][:-1]
        lines[view] = {r['in_front_of']: r for r in rows}
    dims = defaultdict(lambda: [[], []])
    for face, row in leaf_table['pages'].items():
        if face[-1] in 'rv' and not row.get('panel'):
            for i, field in enumerate(('visible_width_mm', 'leaf_height_mm')):
                if row.get(field):
                    dims[face[:-1]][i].append(row[field])
    dimensions = {}
    for reference in edges['leaves']:
        leaf = reference['leaf']
        dimensions[leaf] = [float(np.mean(values)) for values in dims[leaf]]
        model = rebuild(leaf, {k: v[leaf] for k, v in lines.items()}, dimensions[leaf], settings)
        if any(model['edges'][v] != reference[v] for v in lines) or any(model[k] != val for k, val in saved[leaf].items()):
            raise ValueError('Model reproduction differs from saved study: ' + leaf)
        index['surfaces'][leaf] = ph.put(root, model)
    index['model_recipe'] = ph.put(root, dict(dimensions=dimensions, settings=settings,
                                               dimension_source='manuscript/leaves.json.gz'))
    for name in ('leaf_edges.json', 'leaf_surfaces.json', 'head_lines.json', 'tail_lines.json', 'fore_lines.json'):
        index['provenance'][name] = ph.digest((out/name).read_bytes())


def prepare_products(pages, manuscript, mask_names):
    """Refresh portable editions from the original studies, never from a prior export."""
    products = {'page_edges': 'atlas.json', 'foldout_geometry': 'rosettes_review_20261115/geometry.json',
                'cut_profiles': 'page_profiles_20261112/profiles.json.gz'}
    manifest_path = TOOLKIT/'vmsspatial/resources/data_manifest.json'
    manifest = read(manifest_path)
    receipts = {}
    def convert(obj):
        if isinstance(obj, dict):
            return {k:convert(v) for k,v in obj.items()}
        if isinstance(obj, list):
            return [convert(v) for v in obj]
        if isinstance(obj, str) and obj in mask_names:
            return 'manuscript/physical/' + mask_names[obj]
        return portable(obj) if isinstance(obj, str) else obj
    for name, input_path in products.items():
        source = pages/input_path
        path = manuscript/(name+'.json.gz')
        entry = next(e for e in manifest['files'] if e['key'] == 'manuscript/' + path.name)
        packed = gzip.compress(json.dumps(convert(read(source)), ensure_ascii=False, separators=(',', ':'),
                                          allow_nan=False).encode(), mtime=0)
        receipts[name] = ph.digest(source.read_bytes())
        entry.update(bytes=len(packed), sha256=ph.digest(packed), upstream_sha256=receipts[name])
        entry['workspace'] = 'apps/spatial_toolkit/data/' + entry['key']
        entry['url'] = 'https://eo777.github.io/vms-spatial/data/' + entry['key']
        if path.read_bytes() != packed:
            ph.write_atomic(path, packed)
    ph.write_atomic(manifest_path, (json.dumps(manifest, indent=2, ensure_ascii=False)+'\n').encode())
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=TOOLKIT.parents[1])
    parser.add_argument('--out', type=Path, default=ph.default_root())
    parser.add_argument('--prepare-products', action='store_true', help='also refresh the toolkit editions of the three source-path-bearing products')
    args = parser.parse_args()
    workspace, root = args.workspace.resolve(), args.out.resolve()
    before = (root/'index.json').read_bytes() if (root/'index.json').exists() else None
    study = workspace/'research/bifolium_drift_20261030/msi_parchment'
    pages = study/'page_edges'
    atlas = read(pages/'atlas.json')
    manuscript = TOOLKIT/'data/manuscript'
    registrations = read(manuscript/'registrations.json.gz')['sources']['beinecke']
    folds = {r['source_id']: r for r in read(manuscript/'foldout_geometry.json.gz')['observations']}
    profiles = read(manuscript/'cut_profiles.json.gz')['profiles']
    by_profile = {p['id']: p for p in profiles}
    from vmsspatial.physical_build import producers
    if before and (json.loads(before).get('revised_sources') or json.loads(before).get('model_revised')):
        raise ValueError('An edited physical collection is active. Import a baseline into an empty --out directory.')
    index = dict(schema=1, captures={}, folios={}, surfaces={}, provenance={}, producers=producers())
    captures, by_face = {}, {}
    mask_names = {}

    def mask_asset(meta):
        path = workspace/meta['path']
        raw = path.read_bytes()
        if ph.digest(raw) != meta['sha256']:
            raise ValueError('Mask checksum changed: ' + path.name)
        ref = ph.put(root, raw, 'png')
        mask_names[meta['path']] = ref
        return dict(asset=ref, **{k:meta[k] for k in ('size','meaning','matrix_source_to_panel','panel_id') if k in meta})

    for row in atlas['outline_models']:
        sid = row['source_id']
        source = atlas['sources'][sid]
        cap = dict(source_id=sid, source_sha256=source['sha256'], size=row['native_size'],
                   label=source['label'], photo=source['native_url'], credit=source['credit'],
                   components=[], damage=[], observed=[], aliases=[])
        for model in row.get('components', [row]):
            pid = 'profile:' + (model['id'] if 'components' in row else sid)
            profile = by_profile[pid]
            geometry = dict(id=model['id'], folio=model['folio'], status=model.get('status', row['status']),
                            edges=model['edges'], profile=pid, mask_keys={k:model[k]['path'] for k in ph.MASK_ROLES if k in model},
                            masks={k:mask_asset(model[k]) for k in ph.MASK_ROLES if k in model})
            cap['components'].append(geometry)
            cap['aliases'].extend(profile.get('page_aliases', []))
            if model['folio']:
                cap['aliases'].append(model['folio'])
                by_face[model['folio']] = cap
            for edge in profile['edges'].values():
                for span in edge['supported_spans']:
                    cap['observed'].append(dict(edge=edge['edge'], status=span['status'], id=span['id'],
                                                points=span['points_native'], component=model['id']))
        if 'components' in row:
            cap['union'] = mask_asset(row['envelope_mask'])
            cap['union_key'] = row['envelope_mask']['path']
        if sid in folds:
            f = folds[sid]
            cap['panels'] = [{k:p[k] for k in ('folio','polygon_native')} for p in f['panels']]
            cap['folds'] = [p['points_native'] for p in f['folds']]
            cap['aliases'].extend(f['aliases'])
        cap['aliases'] = sorted(set(cap['aliases']))
        cap['registrations'] = {}
        for alias in cap['aliases']:
            reg = registrations.get(alias) or {}
            if reg.get('ok') and reg.get('image_id') == source['image_id'] and reg['image_size'] == cap['size']:
                cap['registrations'][alias] = {k:reg[k] for k in ('matrix','residual_px','flags')}
        captures[sid] = cap
        for alias in cap['aliases']:
            index['folios'].setdefault(alias, []).append(sid)

    damage_records(study/'regional_sampling/stain_track', pages, captures, by_face, index['provenance'])
    for sid, cap in captures.items():
        measure_capture(root, cap)
        index['captures'][sid] = ph.put(root, cap)
    index['mask_paths'] = mask_names
    import_model(workspace/'research/edge_stack_20261111', atlas, read(manuscript/'leaves.json.gz'), root, index)
    index['provenance']['atlas.json'] = ph.digest((pages/'atlas.json').read_bytes())
    if args.prepare_products:
        if root != ph.default_root().resolve():
            raise ValueError('--prepare-products needs the toolkit destination')
        index['provenance'].update(prepare_products(pages, manuscript, mask_names))
    commit_index(root, index, before)
    if args.prepare_products:
        manifest_path = TOOLKIT/'vmsspatial/resources/data_manifest.json'
        manifest = read(manifest_path)
        manifest['physical_collection'] = dict(sha256=ph.digest((root/'index.json').read_bytes()),
            url='https://eo777.github.io/vms-spatial/data/manuscript/physical/',
            workspace='apps/spatial_toolkit/data/manuscript/physical')
        ph.write_atomic(manifest_path, (json.dumps(manifest, indent=2, ensure_ascii=False)+'\n').encode())
    print(f"Imported {len(captures)} captures, {len(mask_names)} masks and {len(index['surfaces'])} verified surfaces.")


if __name__ == '__main__':
    main()
