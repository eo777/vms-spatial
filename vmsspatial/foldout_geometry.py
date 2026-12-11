"""Source-native foldout envelopes, approximate folds and named panel regions.

Panel boundaries include creases and binding entries. They are not four free
cuts, and this product never turns a folded presentation into a metric sheet.
"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import re

import numpy as np

from . import paths
from .page_edges import EdgeDataError

PRODUCT_KEY = 'manuscript/foldout_geometry.json.gz'
FOLD_ROLES = frozenset(('internal_crease', 'binding_entry', 'folded_surface_limit'))
BOUNDARY_ROLES = FOLD_ROLES | {'visible_cut_contour', 'occluded_boundary', 'image_crop'}


def _path(value, size, *, closed=False):
    try:
        points = np.asarray(value, dtype=float)
    except (ValueError, TypeError):
        raise EdgeDataError('foldout geometry: invalid native path') from None
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < (4 if closed else 2)
            or not np.isfinite(points).all() or np.any(points < 0)
            or np.any(points > np.asarray(size))):
        raise EdgeDataError('foldout geometry: path outside native source frame')
    if closed and not np.allclose(points[0], points[-1], atol=.001):
        raise EdgeDataError('foldout geometry: open panel or outer envelope')


def validate(bundle, atlas=None):
    if (bundle.get('schema_version') != 1 or bundle.get('frame') != 'image'
            or bundle.get('warp') != 'recorded' or not bundle.get('sheet_id')):
        raise EdgeDataError('foldout geometry: unsupported schema or frame')
    atlas = atlas.bundle if hasattr(atlas, 'bundle') else atlas
    sources = bundle.get('sources')
    rows = bundle.get('observations')
    if not isinstance(sources, dict) or not isinstance(rows, list) or not rows:
        raise EdgeDataError('foldout geometry: sources and observations required')
    ids, source_ids = set(), set()
    for row in rows:
        sid = row.get('source_id')
        source = sources.get(sid, {})
        size = row.get('native_size')
        if (not row.get('id') or row['id'] in ids or sid in source_ids
                or row.get('frame') != 'image' or row.get('warp') != 'recorded'
                or not re.fullmatch(r'[0-9a-f]{64}', str(row.get('source_sha256', '')))
                or row['source_sha256'] != source.get('sha256')
                or not isinstance(size, list) or len(size) != 2
                or not all(isinstance(x, int) and x > 0 for x in size)
                or size != [source.get('width'), source.get('height')]):
            raise EdgeDataError('foldout geometry: duplicate or stale source observation')
        if atlas is not None:
            actual = atlas.get('sources', {}).get(sid, {})
            if (actual.get('sha256') != row['source_sha256']
                    or [actual.get('width'), actual.get('height')] != size):
                raise EdgeDataError('foldout geometry: source differs from atlas')
        ids.add(row['id']); source_ids.add(sid)
        if not row.get('outline_ref'):
            raise EdgeDataError('foldout geometry: original envelope reference required')
        _path(row.get('outer_contour_native'), size, closed=True)
        if not isinstance(row.get('aliases', []), list) or not all(isinstance(x, str) and x for x in row.get('aliases', [])):
            raise EdgeDataError('foldout geometry: invalid page aliases')
        if not isinstance(row.get('folds'), list) or not row['folds'] or not isinstance(row.get('panels'), list) or not row['panels']:
            raise EdgeDataError('foldout geometry: nonempty fold and named panel geometry required')
        fold_ids = set()
        for fold in row.get('folds', []):
            if (not fold.get('id') or fold['id'] in fold_ids or fold.get('role') not in FOLD_ROLES
                    or fold.get('status') != 'approximate' or not fold.get('provenance')):
                raise EdgeDataError('foldout geometry: folds need unique IDs, non-cut roles and approximate provenance')
            fold_ids.add(fold['id'])
            _path(fold.get('points_native'), size)
        panel_ids = set()
        for panel in row.get('panels', []):
            folio = panel.get('folio')
            if not folio or folio in panel_ids:
                raise EdgeDataError('foldout geometry: missing or duplicate panel folio')
            panel_ids.add(folio)
            _path(panel.get('polygon_native'), size, closed=True)
            roles = panel.get('boundary_roles', {})
            values = list(roles.values()) if isinstance(roles, dict) else roles
            if not isinstance(values, list) or not values or any(role not in BOUNDARY_ROLES for role in values):
                raise EdgeDataError('foldout geometry: explicit panel boundary roles required')
            if panel.get('complete_free_cut') is True or panel.get('comparison_eligible') is True:
                raise EdgeDataError('foldout geometry: panel subdivisions cannot become complete free-cut profiles')


def _panel_matches(panel, name):
    folio = panel['folio']
    return (name == folio or name == panel.get('physical_leaf_id')
            or name in panel.get('aliases', [])
            or bool(re.fullmatch(r'f\d+[rv]', name) and re.fullmatch(re.escape(name) + r'\d*', folio)))


class FoldoutGeometry:
    def __init__(self, bundle, atlas=None):
        validate(bundle, atlas)
        self._bundle = deepcopy(bundle)

    @property
    def bundle(self):
        return deepcopy(self._bundle)

    def observations(self):
        return deepcopy(self._bundle['observations'])

    def photograph(self, identifier):
        """One complete source observation, by source ID, image ID or record ID."""
        rows = [row for row in self._bundle['observations']
                if identifier in (row['id'], row['source_id'], row['source_id'].split(':')[-1])]
        if len(rows) != 1:
            raise EdgeDataError(f'unknown or ambiguous foldout photograph {identifier!r}')
        return deepcopy(rows[0])

    def page(self, identifier):
        """All observations of a named panel, face or physical leaf.

        Each result retains the full photographed envelope and approximate
        folds for context, but ``panels`` includes only the requested region.
        A sheet alias such as fRos returns all its panels. No flattening or
        reconstruction of an unphotographed face is performed.
        """
        result = []
        for row in self._bundle['observations']:
            panels = [panel for panel in row.get('panels', []) if _panel_matches(panel, identifier)]
            if not panels and identifier in row.get('aliases', []) and not re.fullmatch(r'f\d+(?:[rv]\d*)?', identifier):
                panels = row.get('panels', [])
            if panels:
                record = deepcopy(row)
                record['panels'] = deepcopy(panels)
                record['requested_page'] = identifier
                record['complete_free_cut'] = False
                result.append(record)
        if not result:
            raise EdgeDataError(f'unknown foldout page {identifier!r}')
        return result


def load(path=None, *, atlas=None, physical_data=None):
    from . import physical_profiles
    dataset = physical_profiles.active(physical_data) if path is None or physical_data is not None else None
    path = Path(path) if path else paths.resolve(PRODUCT_KEY)
    with (gzip.open if path.suffix == '.gz' else open)(path, 'rt', encoding='utf-8') as handle:
        bundle = json.load(handle)
    rows = {row['source_id']: row for row in bundle['observations']}
    for cap in physical_profiles.revised(dataset):
        for component in cap['components']:
            physical_profiles.update_foldout(rows.get(cap['source_id']), component)
    return FoldoutGeometry(bundle, atlas)
