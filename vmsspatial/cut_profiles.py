"""Page-centred cut profiles and gap-aware shape comparisons.

Coordinates are independently oriented about each page's binding entry, then
isotropically scaled to height 1000. They are comparison coordinates, never a
registration between photographs or a measurement in millimetres.
"""
from copy import deepcopy
import gzip
import json
from pathlib import Path

import numpy as np

from . import paths
from .page_edges import EdgeDataError

PRODUCT_KEY = 'manuscript/cut_profiles.json.gz'
CUT_EDGES = ('top', 'outer', 'bottom')
EDGES = (*CUT_EDGES, 'fold')


def transform(points, matrix):
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ np.asarray(matrix).T
    return p[:, :2] / p[:, 2:]


def independent_frame(edges):
    """One rotation/reflection and isotropic scale, independent of any match."""
    fold = np.asarray(edges['fold']['points_native'], float)
    start, end = fold[np.argmin(fold[:, 1])], fold[np.argmax(fold[:, 1])]
    y = end - start
    height = float(np.linalg.norm(y))
    if height <= 0:
        raise EdgeDataError('degenerate binding-entry reference')
    y /= height
    x = np.array([y[1], -y[0]])
    if np.mean((np.asarray(edges['outer']['points_native']) - start) @ x) < 0:
        x = -x
    matrix = np.array([[x[0], x[1], -start @ x],
                       [y[0], y[1], -start @ y], [0., 0., 1.]])
    matrix[:2] *= 1000 / height
    return matrix, height


def sample_path(points, edge, count=321):
    """Sample an anatomical path; coordinate values are never stretched to fit."""
    a = np.asarray(points, float)
    along = 1 if edge in ('outer', 'fold') else 0
    across = 1 - along
    order = np.argsort(a[:, along], kind='stable')
    a = a[order]
    t, inverse = np.unique(a[:, along], return_inverse=True)
    z = np.bincount(inverse, weights=a[:, across]) / np.bincount(inverse)
    if len(t) < 2 or t[-1] <= t[0]:
        raise EdgeDataError('profile has no along-edge extent')
    q = np.linspace(t[0], t[-1], count)
    out = np.empty((count, 2))
    out[:, along], out[:, across] = q, np.interp(q, t, z)
    return out


def supported_values(edge, *, reviewed_only=False):
    """Return observations on the profile grid, retaining every unsupported gap.

    Overlapping spans that disagree beyond their combined uncertainty become
    unknown rather than being averaged into a new cut.
    """
    grid = np.asarray(edge['points_profile'], float)
    name = edge['edge']
    along = 1 if name in ('outer', 'fold') else 0
    across = 1 - along
    q = grid[:, along]
    values = np.full(len(q), np.nan)
    uncertainty = np.zeros(len(q))
    conflict = np.zeros(len(q), bool)
    for span in edge.get('supported_spans', []):
        if reviewed_only and span['status'] != 'reviewed':
            continue
        p = np.asarray(span['points_profile'], float)
        order = np.argsort(p[:, along])
        p = p[order]
        mask = (q >= p[0, along]) & (q <= p[-1, along])
        candidate = np.interp(q, p[:, along], p[:, across])
        radius = float(span.get('uncertainty_profile', 0))
        overlap = mask & np.isfinite(values)
        conflict |= overlap & (np.abs(values - candidate) > np.maximum(1., uncertainty + radius))
        new = mask & ~np.isfinite(values)
        values[new], uncertainty[new] = candidate[new], radius
    values[conflict] = np.nan
    return values, conflict


def signature(points):
    """Broad cut shape, with angle and departure from a straight chord separate."""
    a = np.asarray(points, float)
    chord = a[-1] - a[0]
    length = float(np.linalg.norm(chord))
    normal = np.array([-chord[1], chord[0]]) / max(length, 1e-12)
    residual = (a - a[0]) @ normal
    smooth = np.stack([np.convolve(np.pad(a[:, k], (4, 4), mode='edge'),
                                    np.ones(9) / 9, mode='valid') for k in (0, 1)], axis=1)
    tangent = np.unwrap(np.arctan2(np.gradient(smooth[:, 1]), np.gradient(smooth[:, 0])))
    tangent_degrees = np.degrees(tangent)
    angle = float(np.degrees(np.arctan2(chord[1], chord[0])))
    # Include both ends: a clipped/angled corner may occupy only a few percent
    # of an otherwise straight edge and must not vanish from the comparison.
    indices = np.arange(len(a))
    turns = tangent_degrees[np.minimum(indices + 6, len(a) - 1)] - tangent_degrees[np.maximum(indices - 6, 0)]
    return dict(residual=residual, tangent_relative_degrees=tangent_degrees - angle,
                chord_angle_degrees=angle,
                excursion_range=float(np.ptp(residual)),
                turn_p95_degrees=float(np.percentile(np.abs(turns), 95)) if len(turns) else 0.,
                chord_length=length)


def compare_edges(a, b, *, basis='confidence'):
    """Compare shape discovery separately from confidence-filtered evidence.

    ``shape`` retains every stored draft sample, including uncertain placement.
    It finds candidates for review; it never promotes those samples to observed
    support. ``confidence`` retains the original uncertainty exclusion gate.
    """
    if basis not in ('shape', 'confidence'):
        raise EdgeDataError('comparison basis must be shape or confidence')
    if a['edge'] != b['edge'] or a['edge'] not in CUT_EDGES:
        raise EdgeDataError('compare the same physical cut, excluding binding entry')
    pa, pb = np.asarray(a['points_profile']).copy(), np.asarray(b['points_profile']).copy()
    if pa.shape != pb.shape:
        raise EdgeDataError('profile sampling differs')
    va, ca = supported_values(a)
    vb, cb = supported_values(b)
    across = 0 if a['edge'] == 'outer' else 1
    pa[np.isfinite(va), across] = va[np.isfinite(va)]
    pb[np.isfinite(vb), across] = vb[np.isfinite(vb)]
    def usable(edge, points, observed, conflict):
        valid = np.ones(len(points), bool)
        for lo, hi in edge.get('uncertain_profile_intervals', []):
            valid[(points[:, 1-across] >= lo) & (points[:, 1-across] <= hi)] = False
        valid[np.isfinite(observed)] = True
        valid[conflict] = False
        return valid
    confident_mask = usable(a, pa, va, ca) & usable(b, pb, vb, cb)
    usable_mask = np.ones(len(pa), bool) if basis == 'shape' else confident_mask
    if usable_mask.sum() < 40 or usable_mask.mean() < .25:
        raise EdgeDataError('too little common profile extent outside recorded uncertainty')
    indices = np.flatnonzero(usable_mask)
    first, last = indices[0], indices[-1] + 1
    mask = usable_mask[first:last]
    sa, sb = signature(pa[first:last]), signature(pb[first:last])
    boundary_rms = float(np.sqrt(np.mean(np.sum((pa[usable_mask] - pb[usable_mask]) ** 2, axis=1))))
    residual_difference = np.abs(sa['residual'] - sb['residual'])[mask]
    residual_rms = float(np.sqrt(np.mean(residual_difference ** 2)))
    residual_p95 = float(np.percentile(residual_difference, 95))
    residual_max = float(residual_difference.max())
    tangent_difference = np.abs(sa['tangent_relative_degrees'] - sb['tangent_relative_degrees'])
    # Do not let smoothing across an explicitly hidden interval create a turn.
    tangent_mask = np.convolve(np.pad(mask.astype(int), (4,4), constant_values=1), np.ones(9), 'valid') == 9
    tangent_p95 = float(np.percentile(tangent_difference[tangent_mask], 95)) if tangent_mask.any() else 0.
    angle = abs(sa['chord_angle_degrees'] - sb['chord_angle_degrees'])
    angle = min(angle, 360 - angle)
    # Angle contributes in the same height-1000 scale as the displacement.
    chord_length = min(sa['chord_length'], sb['chord_length'])
    score = (residual_rms + .5 * residual_p95 + .25 * residual_max
             + chord_length * np.sin(np.radians(angle / 2))
             + .03 * chord_length * np.sin(np.radians(min(tangent_p95, 90))))
    common = np.isfinite(va) & np.isfinite(vb)
    # A short coincident patch is not enough for a page-level shape match.
    enough = common.sum() >= 40 and common.mean() >= .25
    supported_rms = float(np.sqrt(np.mean((va[common] - vb[common]) ** 2))) if enough else None
    return dict(score=round(float(score), 5), boundary_rms=round(boundary_rms, 5),
                shape_residual_rms=round(residual_rms, 5), angle_difference_degrees=round(angle, 5),
                shape_residual_p95=round(residual_p95, 5), shape_residual_max=round(residual_max, 5),
                tangent_mismatch_p95_degrees=round(tangent_p95, 5),
                distinctive=bool(min(sa['excursion_range'], sb['excursion_range']) >= 5),
                excursion_range_a=round(sa['excursion_range'], 5), excursion_range_b=round(sb['excursion_range'], 5),
                common_supported_fraction=round(float(common.mean()), 5),
                common_draft_or_observed_fraction=round(float(usable_mask.mean()), 5),
                common_confident_fraction=round(float(confident_mask.mean()), 5),
                uncertain_samples_included=int((usable_mask & ~confident_mask).sum()),
                excluded_uncertain_samples=int((~usable_mask).sum()),
                supported_score=round(supported_rms, 5) if supported_rms is not None else None,
                conflicting_samples=int(ca.sum() + cb.sum()),
                status='draft_comparison', comparison_basis='complete_profile_shape' if basis == 'shape' else 'confidence_filtered',
                geometry_basis='observed_spans_where_available_draft_elsewhere',
                units='height_normalized_1000')


def whole_summary(by_edge):
    return dict(score=round(float(np.mean([x['boundary_rms'] for x in by_edge.values()])), 5),
                status='draft_comparison', units='height_normalized_1000', edges=by_edge,
                comparison_basis=next(iter(by_edge.values())).get('comparison_basis', 'confidence_filtered'),
                common_draft_or_observed_fraction=round(float(np.mean([x['common_draft_or_observed_fraction'] for x in by_edge.values()])), 5),
                common_confident_fraction=round(float(np.mean([x.get('common_confident_fraction', x['common_draft_or_observed_fraction']) for x in by_edge.values()])), 5),
                uncertain_samples_included=sum(x.get('uncertain_samples_included', 0) for x in by_edge.values()),
                distinctive=any(x['distinctive'] for x in by_edge.values()),
                common_supported_fraction=round(float(np.mean([x['common_supported_fraction'] for x in by_edge.values()])), 5),
                supported_score=round(float(np.mean([x['supported_score'] for x in by_edge.values()])), 5)
                    if all(x['supported_score'] is not None for x in by_edge.values()) else None)


def compare(a, b, edge='whole', *, basis='confidence'):
    if not a['comparison_eligible'] or not b['comparison_eligible']:
        raise EdgeDataError('incomplete or unidentified free-cut profiles require component-specific comparison')
    if edge != 'whole':
        return compare_edges(a['edges'][edge], b['edges'][edge], basis=basis)
    return whole_summary({e: compare_edges(a['edges'][e], b['edges'][e], basis=basis) for e in CUT_EDGES})


def validate(bundle, atlas=None):
    if bundle.get('schema_version') != 1 or bundle.get('transform_kind') != 'independent_page_shape_frame':
        raise EdgeDataError('cut profiles: unsupported schema or coordinate frame')
    if bundle.get('photographic_overlay_allowed') is not False:
        raise EdgeDataError('shape coordinates cannot be overlaid on another photograph')
    atlas = atlas.bundle if hasattr(atlas, 'bundle') else atlas
    ids = set()
    for row in bundle['profiles']:
        if row['id'] in ids:
            raise EdgeDataError('duplicate profile id')
        ids.add(row['id'])
        src = bundle['sources'][row['source_id']]
        if row['source_sha256'] != src['sha256'] or row['native_size'] != [src['width'], src['height']]:
            raise EdgeDataError('profile source/native size mismatch')
        if atlas is not None and src['sha256'] != atlas['sources'][row['source_id']]['sha256']:
            raise EdgeDataError('profile source differs from atlas')
        if row.get('foldout_geometry'):
            from .foldout_geometry import validate as validate_foldout
            if row.get('comparison_eligible') or row.get('normalization_basis') != 'legacy_envelope_frame_not_binding':
                raise EdgeDataError('foldout annotation cannot promote the legacy envelope to a binding-normalized cut')
            validate_foldout(dict(schema_version=1, frame='image', warp='recorded',
                                  sheet_id=row.get('bifolium') or 'source-native-foldout',
                                  sources={row['source_id']:src}, observations=[row['foldout_geometry']]), atlas)
        if set(row['edges']) != set(EDGES):
            raise EdgeDataError('all four profile boundaries must be represented')
        matrix = np.asarray(row['native_to_profile'], float)
        if matrix.shape != (3, 3) or not np.isfinite(matrix).all() or not np.allclose(matrix[2], [0, 0, 1]):
            raise EdgeDataError('invalid profile transform')
        singular = np.linalg.svd(matrix[:2, :2], compute_uv=False)
        if not np.isclose(singular[0], singular[1], rtol=1e-7):
            raise EdgeDataError('profile transform must preserve angles and relative dimensions')
        for edge, data in row['edges'].items():
            if data.get('edge') != edge:
                raise EdgeDataError('profile edge key mismatch')
            candidates = [data, *data.get('supported_spans', [])]
            for span in candidates:
                native = np.asarray(span['points_native'], float)
                shape = np.asarray(span['points_profile'], float)
                if native.ndim != 2 or native.shape[1] != 2 or len(native) < 2 or not np.isfinite(native).all():
                    raise EdgeDataError('invalid native profile points')
                if np.any(native < -1) or np.any(native > np.asarray(row['native_size']) + 1):
                    raise EdgeDataError('profile point outside native photograph')
                if shape.shape != native.shape or not np.allclose(transform(native, matrix), shape, atol=.015):
                    raise EdgeDataError('profile geometry does not match its recorded transform')
            for span in data.get('supported_spans', []):
                if span.get('source_id') != row['source_id'] or span.get('source_sha256') != row['source_sha256']:
                    raise EdgeDataError('supported span is in another source frame')
                if span.get('status') not in ('provisional', 'reviewed') or not span.get('evidence_ref'):
                    raise EdgeDataError('supported span needs status and evidence')
    for pid, groups in [*bundle.get('rankings', {}).items(), *bundle.get('shape_rankings', {}).items()]:
        if pid not in ids:
            raise EdgeDataError('ranking references unknown profile')
        for group in groups.values():
            for match in group:
                if match['profile_id'] not in ids or match['profile_id'] == pid:
                    raise EdgeDataError('ranking references unknown or same profile')
                if not np.isfinite(match['score']) or match['score'] < 0:
                    raise EdgeDataError('ranking needs finite nonnegative score')


class CutProfiles:
    def __init__(self, bundle, atlas=None):
        validate(bundle, atlas)
        self._bundle = deepcopy(bundle)
        self._profiles = {r['id']: r for r in bundle['profiles']}

    def profiles(self, folio=None, *, eligible_only=False):
        """Photograph profiles matching a folio or alias.

        A foldout alias identifies its containing photograph, not an extracted
        free-cut leaf. Use foldout_geometry.page() for its named panel regions.
        """
        return deepcopy([r for r in self._profiles.values()
                         if (folio is None or r['folio'] == folio or r['physical_leaf_id'] == folio
                             or folio in r.get('page_aliases', []))
                         and (not eligible_only or r['comparison_eligible'])])

    def profile(self, identifier):
        if identifier in self._profiles:
            return deepcopy(self._profiles[identifier])
        found = self.profiles(identifier)
        if len(found) != 1:
            raise EdgeDataError(f'unknown or ambiguous profile {identifier!r}; use a source-specific id')
        return found[0]

    def leaf(self, identifier):
        """All photo profiles of one physical leaf, without averaging away curl."""
        found = [r for r in self._bundle.get('leaf_profiles', []) if r['physical_leaf_id'] == identifier]
        if len(found) != 1:
            raise EdgeDataError(f'unknown physical leaf {identifier!r}')
        return deepcopy(found[0])

    def compare(self, a, b, *, edge='whole', basis='confidence'):
        return compare(self.profile(a), self.profile(b), edge, basis=basis)

    def ranked(self, identifier, *, edge='whole', limit=12, supported_only=False, basis='confidence'):
        """Search all eligible profiles; candidates remain draft comparisons.

        Supported-only uses jointly measured intervals and may return no result.
        It does not promote automatic cut observations to reviewed edges.
        Use basis='shape' for discovery across the complete stored profiles;
        uncertainty remains attached instead of silently removing candidates.
        """
        if basis not in ('shape', 'confidence'):
            raise EdgeDataError('comparison basis must be shape or confidence')
        reference = self.profile(identifier)
        rows = []
        for candidate in self._profiles.values():
            if candidate['id'] == reference['id'] or not candidate['comparison_eligible']:
                continue
            try:
                value = compare(reference, candidate, edge, basis=basis)
            except EdgeDataError:
                continue
            if supported_only and value['supported_score'] is None:
                continue
            rows.append(dict(profile_id=candidate['id'], **value))
        rows.sort(key=lambda x: x['supported_score'] if supported_only else x['score'])
        return deepcopy(rows if limit is None else rows[:limit])

    def paired_sheets(self, identifier, *, edge='whole', limit=12, basis='confidence'):
        """Compare both conjugates and both faces using the updated profiles.

        One orientation applies to all four faces. The worst face determines
        the paired score, so a close match on one leaf cannot hide a mismatch
        on its conjugate. Different cut shapes on A and B are allowed.
        """
        if basis not in ('shape', 'confidence'):
            raise EdgeDataError('comparison basis must be shape or confidence')
        groups = {}
        for profile in self._profiles.values():
            if profile.get('bifolium') and profile['comparison_eligible']:
                groups.setdefault(profile['bifolium'], []).append(profile)
        complete = {}
        for sheet, rows in groups.items():
            leaves = sorted({r['physical_leaf_id'] for r in rows}, key=lambda x: int(x[1:]))
            if len(leaves) != 2:
                continue
            slots = {('A' if r['physical_leaf_id'] == leaves[0] else 'B') + r['folio'][-1]: r for r in rows}
            if len(rows) == 4 and set(slots) == {'Ar','Av','Br','Bv'}:
                complete[sheet] = slots
        sheet = identifier if identifier in groups else self.profile(identifier).get('bifolium')
        if sheet not in complete:
            raise EdgeDataError('paired comparison requires both complete ordinary conjugates and both faces')
        mappings = {'direct': dict(zip(('Ar','Av','Br','Bv'), ('Ar','Av','Br','Bv'))),
                    'conjugates_exchanged_faces_reversed': dict(zip(('Ar','Av','Br','Bv'), ('Bv','Br','Av','Ar')))}
        result = []
        for other, slots in complete.items():
            if other == sheet:
                continue
            orientations = {}
            for mode, mapping in mappings.items():
                try:
                    faces = {s: compare(complete[sheet][s], slots[mapping[s]], edge, basis=basis) for s in mapping}
                except EdgeDataError:
                    continue
                orientations[mode] = dict(score=max(x['score'] for x in faces.values()),
                                          slot_mapping=mapping, face_scores=faces)
            if not orientations:
                continue
            best = min(orientations, key=lambda x: orientations[x]['score'])
            result.append(dict(sheet_a=sheet, sheet_b=other, edge=edge, orientation=best,
                               score=orientations[best]['score'], orientations=orientations,
                               status='draft_comparison', comparison_basis='complete_profile_shape' if basis == 'shape' else 'confidence_filtered',
                               historical_order_established=False))
        result.sort(key=lambda x: x['score'])
        return deepcopy(result if limit is None else result[:limit])


def load(path=None, *, atlas=None, physical_data=None):
    from . import physical_profiles
    dataset = physical_profiles.active(physical_data) if path is None or physical_data is not None else None
    path = Path(path) if path else paths.resolve(PRODUCT_KEY)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        bundle = json.load(handle)
    physical_profiles.overlay_profiles(bundle, dataset)
    return CutProfiles(bundle, atlas)
