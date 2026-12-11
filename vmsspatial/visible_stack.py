"""Observed margin ridges and separately supported underlying-leaf identities.

This companion product does not promote draft page outlines or modify the
older ``page_edges.layers`` contract. Unknown ridges remain available for
explicit review; default queries require reviewed physical cuts.
"""
from __future__ import annotations

from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from . import paths
from .page_edges import EdgeDataError

PRODUCT_KEY = 'manuscript/visible_stack.json.gz'


def validate(bundle, atlas=None):
    """Check source/geometry/status bindings, not the truth of visual review."""
    if bundle.get('schema_version') != 1:
        raise EdgeDataError('visible stack: unsupported schema version')
    sources = bundle.get('sources')
    rows = bundle.get('stack_observations')
    if not isinstance(sources, dict) or not isinstance(rows, list):
        raise EdgeDataError('visible stack: sources and stack_observations required')
    if atlas is not None:
        atlas = atlas.bundle if hasattr(atlas, 'bundle') else atlas
        for sid, source in sources.items():
            canonical = atlas['sources'].get(sid, {})
            if any(source.get(k) != canonical.get(k) for k in ('sha256', 'width', 'height')):
                raise EdgeDataError(f'{sid}: stack source differs from atlas')
    ids = set()
    for row in rows:
        rid = row.get('id')
        if not isinstance(rid, str) or not rid or rid in ids:
            raise EdgeDataError('visible stack: missing or duplicate observation id')
        ids.add(rid)
        sid = row.get('source_id')
        if sid not in sources:
            raise EdgeDataError(f'{rid}: unknown current source')
        source = sources[sid]
        size = [source['width'], source['height']]
        if row.get('source_sha256') != source.get('sha256') or row.get('native_size') != size:
            raise EdgeDataError(f'{rid}: current source hash or size differs')
        if row.get('frame') != 'image' or row.get('warp') != 'recorded':
            raise EdgeDataError(f'{rid}: expected native image frame')
        try:
            points = np.asarray(row.get('points_native'), dtype=float)
        except (ValueError, TypeError) as exc:
            raise EdgeDataError(f'{rid}: invalid native points') from exc
        if (points.ndim != 2 or points.shape[1:] != (2,) or len(points) < 2
                or not np.isfinite(points).all() or np.any(points < 0)
                or np.any(points > np.asarray(size))):
            raise EdgeDataError(f'{rid}: native points must be finite and within source')
        if row.get('identity_status') not in ('unknown', 'provisional', 'verified'):
            raise EdgeDataError(f'{rid}: invalid identity status')
        if row.get('cut_status') not in ('unverified_ridge', 'provisional_cut', 'reviewed_cut'):
            raise EdgeDataError(f'{rid}: invalid cut status')
        if row.get('status') not in ('provisional', 'reviewed'):
            raise EdgeDataError(f'{rid}: invalid review status')
        if row.get('visibility') != 'visible':
            raise EdgeDataError(f'{rid}: observed ridge table contains only visible geometry')
        uncertainty = row.get('uncertainty_px')
        if uncertainty is not None and (isinstance(uncertainty, bool)
                or not isinstance(uncertainty, (int, float))
                or not np.isfinite(uncertainty) or uncertainty < 0):
            raise EdgeDataError(f'{rid}: invalid placement uncertainty')
        owner, owner_source = row.get('owner_folio'), row.get('owner_source_id')
        if owner is None:
            if owner_source is not None or row.get('owner_source_sha256') is not None or row['identity_status'] != 'unknown':
                raise EdgeDataError(f'{rid}: unknown ridge must not acquire a source identity')
        else:
            foreground = row.get('role') == 'foreground_seed'
            if owner_source not in sources or (owner_source == sid) != foreground or row['identity_status'] == 'unknown':
                raise EdgeDataError(f'{rid}: only a foreground seed can own its current photograph')
            origin = sources[owner_source]
            if row.get('owner_source_sha256') != origin.get('sha256'):
                raise EdgeDataError(f'{rid}: owner source hash differs')
            if owner != 'f' + origin.get('label', '').removeprefix('f'):
                raise EdgeDataError(f'{rid}: owner folio differs from origin photograph')
            lineage = row.get('lineage', {})
            route = lineage.get('source_ids', [])
            if len(route) < (1 if foreground else 2) or route[0] != owner_source or route[-1] != sid:
                raise EdgeDataError(f'{rid}: owner-to-current lineage required')
            if atlas is not None:
                sequence = atlas.get('sequences', {}).get(lineage.get('sequence_id', row.get('sequence_id')))
                if sequence is None:
                    raise EdgeDataError(f'{rid}: unknown cover sequence')
                order = sequence['anchor_source_ids'] + sequence['source_ids']
                if any(s not in order for s in route):
                    raise EdgeDataError(f'{rid}: lineage leaves its cover sequence')
                positions = [order.index(s) for s in route]
                if any(b <= a for a, b in zip(positions, positions[1:])):
                    raise EdgeDataError(f'{rid}: lineage must advance from the cover')
                if lineage.get('complete') and any(b != a + 1 for a, b in zip(positions, positions[1:])):
                    raise EdgeDataError(f'{rid}: complete local lineage cannot skip a capture')
        evidence = row.get('evidence')
        if not isinstance(evidence, dict):
            raise EdgeDataError(f'{rid}: evidence required')
        if row['identity_status'] == 'verified' or row['cut_status'] == 'reviewed_cut':
            review = evidence.get('native_review', {})
            if (row['status'] != 'reviewed' or not review.get('reason') or not review.get('reference')
                    or review.get('source_sha256') != row['source_sha256']
                    or review.get('owner_source_sha256') != row.get('owner_source_sha256')
                    or any(not re.fullmatch('[0-9a-f]{64}', str(review.get(k,'')))
                           for k in ('review_note_sha256','proof_sha256','geometry_sha256'))):
                raise EdgeDataError(f'{rid}: reviewed claims require source-bound native review')
            geometry_hash = hashlib.sha256(json.dumps(row['points_native'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
            if review['geometry_sha256'] != geometry_hash:
                raise EdgeDataError(f'{rid}: reviewed cut geometry changed')
        if evidence.get('historical_adjacency_established') or evidence.get('contact_causation_established'):
            raise EdgeDataError(f'{rid}: a visible stack observation cannot establish historical contact')
    surfaces = bundle.get('surface_observations', [])
    if not isinstance(surfaces, list):
        raise EdgeDataError('visible stack: surface_observations must be a list')
    for row in surfaces:
        rid = row.get('id')
        if not isinstance(rid, str) or not rid or rid in ids:
            raise EdgeDataError('visible stack: missing or duplicate surface id')
        ids.add(rid)
        sid, origin = row.get('source_id'), row.get('origin_source_id')
        if sid not in sources or origin not in sources or sid == origin:
            raise EdgeDataError(f'{rid}: surface requires distinct known source and owner')
        if (row.get('frame') != 'image' or row.get('warp') != 'recorded'
                or row.get('kind') != 'exposed_surface' or row.get('points_native') != []
                or row.get('visibility') != 'visible'):
            raise EdgeDataError(f'{rid}: surface witnesses cannot invent cut geometry')
        if (row.get('source_sha256') != sources[sid]['sha256']
                or row.get('origin_source_sha256') != sources[origin]['sha256']
                or row.get('native_size') != [sources[sid]['width'], sources[sid]['height']]
                or row.get('folio') != 'f' + sources[origin].get('label', '').removeprefix('f')):
            raise EdgeDataError(f'{rid}: surface source or owner binding differs')
        if (row.get('status') not in ('reviewed', 'provisional')
                or row.get('identity_status') not in ('verified', 'provisional')
                or row.get('visibility_status') not in ('verified', 'provisional')):
            raise EdgeDataError(f'{rid}: invalid surface review state')
        lineage = row.get('lineage', {})
        route = lineage.get('source_ids', [])
        if len(route) < 2 or route[0] != origin or route[-1] != sid or any(s not in sources for s in route):
            raise EdgeDataError(f'{rid}: surface owner-to-current route required')
        if atlas is not None:
            sequence = atlas.get('sequences', {}).get(lineage.get('sequence_id'))
            if sequence is None:
                raise EdgeDataError(f'{rid}: unknown surface sequence')
            order = sequence['anchor_source_ids'] + sequence['source_ids']
            if any(s not in order for s in route):
                raise EdgeDataError(f'{rid}: surface route leaves sequence')
            positions = [order.index(s) for s in route]
            if any(b <= a or (lineage.get('complete') and b != a + 1) for a, b in zip(positions, positions[1:])):
                raise EdgeDataError(f'{rid}: invalid surface sequence continuity')
        evidence = row.get('evidence', {})
        patches = evidence.get('patches')
        if not isinstance(patches, list) or not patches:
            raise EdgeDataError(f'{rid}: surface needs native material witnesses')
        for patch in patches:
            for key, source_id in (('origin_box', origin), ('current_box', sid)):
                box = np.asarray(patch.get(key), dtype=float)
                size = np.array([sources[source_id]['width'], sources[source_id]['height']])
                if (box.shape != (4,) or not np.isfinite(box).all() or np.any(box[:2] < 0)
                        or np.any(box[2:] > size) or np.any(box[2:] <= box[:2])):
                    raise EdgeDataError(f'{rid}: invalid native surface witness box')
            if (patch.get('origin_source_sha256') != sources[origin]['sha256']
                    or patch.get('current_source_sha256') != sources[sid]['sha256']):
                raise EdgeDataError(f'{rid}: stale material witness source')
            ncc = patch.get('ncc')
            if isinstance(ncc, bool) or not isinstance(ncc, (int, float)) or not np.isfinite(ncc) or not -1 <= ncc <= 1:
                raise EdgeDataError(f'{rid}: invalid material correlation')
        if row['identity_status'] == 'verified':
            review = evidence.get('native_review', {})
            if (row['status'] != 'reviewed' or row['visibility_status'] != 'verified'
                    or not review.get('reason') or not review.get('reference')
                    or review.get('source_sha256') != row['source_sha256']
                    or review.get('owner_source_sha256') != row['origin_source_sha256']
                    or any(not re.fullmatch('[0-9a-f]{64}', str(review.get(k, '')))
                           for k in ('review_note_sha256', 'proof_sha256', 'patch_geometry_sha256'))):
                raise EdgeDataError(f'{rid}: verified surface requires source-bound native review')
            patch_hash = hashlib.sha256(json.dumps(patches, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            if review['patch_geometry_sha256'] != patch_hash:
                raise EdgeDataError(f'{rid}: reviewed material witness geometry changed')
        if evidence.get('historical_adjacency_established') or evidence.get('contact_causation_established'):
            raise EdgeDataError(f'{rid}: material identity cannot establish historical contact')


class VisibleStack:
    def __init__(self, bundle, atlas=None):
        validate(bundle, atlas)
        self._bundle = deepcopy(bundle)

    @property
    def summary(self):
        return deepcopy(self._bundle.get('summary', {}))

    def observations(self, source_id=None, owner_folio=None, *, reviewed_only=True,
                     identified_only=False, include_foreground=False):
        """Return separate visible spans; no joining across gaps or holders.

        ``reviewed_only=False`` explicitly includes unverified ridges and
        provisional identities. Those are review candidates, not physical cuts.
        """
        if source_id is not None and source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        return deepcopy([r for r in self._bundle['stack_observations']
            if (source_id is None or r['source_id'] == source_id)
            and (owner_folio is None or r['owner_folio'] == owner_folio)
            and (include_foreground or r.get('role') != 'foreground_seed')
            and (not identified_only or r['identity_status'] == 'verified')
            and (not reviewed_only or (r['status'] == 'reviewed' and r['cut_status'] == 'reviewed_cut'))])

    def assessment(self, source_id):
        """Return coverage and unresolved-region notes, never an absence claim."""
        if source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        return deepcopy([r for r in self._bundle.get('assessments', []) if r['source_id'] == source_id])

    def surfaces(self, source_id=None, owner_folio=None, *, verified_only=True):
        """Material witness boxes, independently of any physical-cut claim."""
        if source_id is not None and source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        return deepcopy([r for r in self._bundle.get('surface_observations', [])
            if (source_id is None or r['source_id'] == source_id)
            and (owner_folio is None or r['folio'] == owner_folio)
            and (not verified_only or (r['status'] == 'reviewed'
                and r['identity_status'] == 'verified' and r['visibility_status'] == 'verified'))])


def load(path=None, *, atlas=None):
    path = Path(path) if path is not None else paths.resolve(PRODUCT_KEY)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        return VisibleStack(json.load(handle), atlas)
