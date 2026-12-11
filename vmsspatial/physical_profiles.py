"""Apply the active mask revision to the toolkit's named sides and cut comparisons."""
import numpy as np

from . import physical as ph


def active(explicit=None):
    if explicit is not None:
        return explicit
    if (ph.default_root()/'index.json').is_file():
        return ph.load()
    return None


def revised(dataset):
    if dataset is not None:
        for sid in dataset.index.get('revised_sources', []):
            yield dataset.capture(sid)


def descriptor(asset):
    return dict({k:v for k,v in asset.items() if k != 'asset'}, path='manuscript/physical/'+asset['asset'],
                sha256=asset['asset'].split('/')[1].split('.')[0])


def overlay_outlines(bundle, dataset):
    rows = {r['source_id']:r for r in bundle.get('outline_models', [])}
    for cap in revised(dataset):
        row = rows[cap['source_id']]
        if row['source_sha256'] != cap['source_sha256']:
            raise ValueError('Mask revision and outline photograph differ')
        models = {c['id']:c for c in row.get('components', [row])}
        for c in cap['components']:
            if not c.get('revised'):
                continue
            surface = models[c['id']]
            surface.update(edges=c['edges'], points_native=c['ring'], status='provisional',
                           mask_revision=c['revision'], contact_edge_reviews=[])
            if 'model_status' in surface:
                surface['model_status'] = 'provisional'
            surface['coverage'].update(visible_reviewed_fraction=None, complete_physical_cut_measured=False)
            if 'components' in row:
                row['status'] = 'provisional'
                if 'model_status' in row:
                    row['model_status'] = 'provisional'
            for role in ph.MASK_ROLES:
                if role in c['masks']:
                    surface[role] = descriptor(c['masks'][role])
                else:
                    surface.pop(role, None)
            if len(row.get('components', [])) == 1 and 'edges' in row:
                row.update(edges=c['edges'], points_native=c['ring'], coverage=surface['coverage'])
        if cap.get('union'):
            row['envelope_mask'] = descriptor(cap['union'])


def update_foldout(row, component):
    if row and row['outline_ref']['id'] == component['id'] and component.get('revised'):
        row.update(outer_contour_native=component['ring'], mask_revision=component['revision'])
        for segment in row.get('outline_segments', []):
            if segment['edge'] in component['edges']:
                segment.update(points_native=component['edges'][segment['edge']]['points_native'],
                               support_review='recheck after mask revision')


def overlay_profiles(bundle, dataset):
    from . import cut_profiles as cp
    rows = {r['id']:r for r in bundle['profiles']}
    for cap in revised(dataset):
        support = {s['id']:s for s in cap['observed']}
        for c in cap['components']:
            p = rows[c['profile']]
            if not (c.get('revised') or cap.get('support_revised')):
                continue
            if p['source_sha256'] != cap['source_sha256']:
                raise ValueError('Mask revision and cut profile photograph differ')
            matrix = np.asarray(p['native_to_profile'])
            if c.get('revised'):
                matrix, height = cp.independent_frame(c['edges'])
                p.update(native_to_profile=matrix.round(12).tolist(), reference_height_native=round(height,6))
                p.update(model_geometry_sha256=ph.digest(ph.json_bytes(c['edges'])), mask_revision=c['revision'])
                update_foldout(p.get('foldout_geometry'), c)
            for name, side in p['edges'].items():
                raw = c['edges'][name]
                if c.get('revised'):
                    shape = cp.transform(raw['points_native'], matrix)
                    samples = cp.sample_path(shape, name)
                    axis = 1 if name in ('outer','fold') else 0
                    uncertain = []
                    for span in raw.get('uncertain_spans', []):
                        points = shape[span['start']:span['end']+1,axis]
                        uncertain.append([float(points.min()),float(points.max())])
                    side.update(points_profile=samples.round(4).tolist(),
                                points_native=cp.transform(samples, np.linalg.inv(matrix)).round(4).tolist(),
                                uncertain_profile_intervals=uncertain, uncertain_spans=raw.get('uncertain_spans', []),
                                draft_reason=raw.get('reason'))
                kept = []
                for span in side['supported_spans']:
                    decision = support.get(span['id'], {})
                    if decision.get('status') == 'withdrawn' or decision.get('needs_review'):
                        continue
                    span['status'] = decision.get('status',span['status'])
                    span['points_profile'] = cp.transform(span['points_native'],matrix).round(4).tolist()
                    kept.append(span)
                side.update(supported_spans=kept, status='partially_supported' if kept else 'draft')
                values, conflicts = cp.supported_values(side)
                reviewed, _ = cp.supported_values(side, reviewed_only=True)
                side.update(supported_fraction=round(float(np.isfinite(values).mean()),5),
                            reviewed_fraction=round(float(np.isfinite(reviewed).mean()),5),
                            conflicting_support_samples=int(conflicts.sum()))
    # Public ranked(), compare() and paired_sheets() compute from the resulting profiles.
