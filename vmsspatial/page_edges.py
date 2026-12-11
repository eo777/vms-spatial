"""Source-specific page-edge observations, projected ruler measurements and cut profiles.

This product is separate from the toolkit's word-coordinate and flattened-page
tables. Every polyline belongs to one named photograph. A hidden interval is a
gap between observations, never an interpolated connection. Separate complete
outline models can retain explicitly marked continuations under obscurations.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from . import paths

PRODUCT_KEY = 'manuscript/page_edges.json.gz'
SCHEMA_VERSION = 1
EDGES = ('top', 'bottom', 'outer', 'fold', 'mark')
KINDS = ('visible_edge', 'occluded_edge', 'overlap_mark', 'stack_edge')
STATUSES = ('reviewed', 'provisional')
REVIEW_CONTRACT = 'visible_contour_v2'
OUTSIDE_SURFACES = ('identified_predecessor', 'unidentified_underleaf', 'background', 'binding', 'facing_leaf')
CONTACT_REVIEW_BASIS = 'native_cross_surface_cut_verification'


class EdgeDataError(ValueError):
    """Invalid or incompatible edge evidence; the message names the offending item."""


def _matrix(value, label='matrix'):
    try:
        m = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise EdgeDataError(f'{label}: expected a finite, nonsingular 3 by 3 matrix') from exc
    if m.shape != (3, 3) or not np.isfinite(m).all() or np.linalg.matrix_rank(m) != 3:
        raise EdgeDataError(f'{label}: expected a finite, nonsingular 3 by 3 matrix')
    return m / np.max(np.abs(m))


def _points(value, label='points', minimum=2):
    try:
        p = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise EdgeDataError(f'{label}: expected finite [x, y] points') from exc
    if p.ndim != 2 or p.shape[1] != 2 or len(p) < minimum or not np.isfinite(p).all():
        raise EdgeDataError(f'{label}: expected at least {minimum} finite [x, y] points')
    return p


def _uncertainty(value, label):
    if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                              or not np.isfinite(value) or value < 0):
        raise EdgeDataError(f'{label}: uncertainty must be null or a finite nonnegative number')


def _within(p, source, label):
    if np.any(p < -1e-7) or np.any(p > np.array([source['width'], source['height']]) + 1e-7):
        raise EdgeDataError(f'{label}: points outside source {source["id"]} image bounds')


def outline_span_sha256(points):
    """Bind a native cut review to exact, ordered coordinates (no rounding)."""
    data=json.dumps(_points(points).tolist(),separators=(',',':'),allow_nan=False).encode('ascii')
    return hashlib.sha256(data).hexdigest()


def _path_hits_band(path,polygon):
    """Conservative closed-polygon intersection, including a touching path."""
    p,q=np.asarray(path,float),np.asarray(polygon,float)
    if np.any(p.max(axis=0)<q.min(axis=0)) or np.any(q.max(axis=0)<p.min(axis=0)):
        return False
    def cross(a,b):return a[0]*b[1]-a[1]*b[0]
    for a,b in zip(p,p[1:]):
        for c,d in zip(q,q[1:]):
            if np.any(np.maximum(a,b)<np.minimum(c,d)) or np.any(np.maximum(c,d)<np.minimum(a,b)):
                continue
            if cross(b-a,c-a)*cross(b-a,d-a)<=0 and cross(d-c,a-c)*cross(d-c,b-c)<=0:
                return True
    # No crossings: one path endpoint inside the polygon means overlap.
    x,y=p[0];inside=False
    for a,b in zip(q,q[1:]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside


def _contact_review(surface,source_id,review,sources,observations):
    """Evaluate opt-in proof; a stale review must not hide a display draft."""
    result=dict(review_id=review.get('id') if isinstance(review,dict) and isinstance(review.get('id'),str) else None,eligible=False,reasons=[])
    reasons=result['reasons']
    if not isinstance(review,dict):
        reasons.append('Review must be an explicit evidence record.');return result
    if not isinstance(review.get('id'),str) or not review['id']:
        reasons.append('Review has no evidence identifier.')
    if review.get('status')!='verified' or review.get('basis')!=CONTACT_REVIEW_BASIS:
        reasons.append('No explicit native cross-surface cut verification.')
    if not isinstance(review.get('reason'),str) or not review['reason'].strip():
        reasons.append('The cut/ownership decision has no explanation.')
    folio=surface.get('folio')
    if not folio or surface.get('ownership_status') not in (None,'catalog_face_identified'):
        reasons.append('The owning component folio is unresolved.')
    expected=sources[source_id].get('sha256')
    if not expected or review.get('source_sha256')!=expected:
        reasons.append('Review source hash is missing or stale.')
    edge_name=review.get('edge');edge=surface.get('edges',{}).get(edge_name) if isinstance(edge_name,str) else None
    start,end=review.get('start'),review.get('end')
    if (not isinstance(edge,dict) or any(isinstance(v,bool) or not isinstance(v,int) for v in (start,end)) or
            not 0<=start<end<len(edge.get('points_native',[]))):
        reasons.append('Review does not identify a valid side span.');return result
    points=edge['points_native'][start:end+1]
    span_hash=outline_span_sha256(points)
    result.update(edge=edge_name,start=start,end=end,span_geometry_sha256=span_hash)
    if review.get('span_geometry_sha256')!=span_hash:
        reasons.append('Reviewed span geometry has changed or has no exact hash.')
    roles={edge.get('boundary_role')}
    if roles=={'mixed_surface_boundary'}:
        roles={s.get('boundary_role') for s in edge.get('role_spans',[]) if max(start,s['start'])<min(end,s['end'])}
    if roles!={'visible_cut_contour'} or edge_name=='fold':
        reasons.append('Crop, fold, binding or unspecified boundary is not a verified free cut.')
    if edge.get('status') in ('occluded','modeled') or any(max(start,s['start'])<min(end,s['end']) for s in edge.get('uncertain_spans',[])):
        reasons.append('The span includes concealed or explicitly uncertain geometry.')
    bands=edge.get('uncertainty_bands_native') or ([edge['uncertainty_band_native']] if edge.get('uncertainty_band_native') else [])
    if any(_path_hits_band(points,b['points']) for b in bands):
        reasons.append('The span intersects a holder or boundary uncertainty band.')
    obs=observations.get(review.get('observation_id')) if isinstance(review.get('observation_id'),str) else None
    if not obs:
        reasons.append('Referenced visible-contour observation is missing.')
    else:
        if (obs.get('review_contract')!=REVIEW_CONTRACT or obs.get('status')!='reviewed' or
                obs.get('visibility')!='visible' or obs.get('kind') not in ('visible_edge','stack_edge') or
                obs.get('boundary_role')!='visible_cut_contour'):
            reasons.append('Referenced observation does not verify a visible physical cut.')
        if obs.get('source_id')!=source_id or obs.get('folio')!=folio or obs.get('edge')!=edge_name:
            reasons.append('Observation source, owning folio or side differs from the draft span.')
        if outline_span_sha256(obs['points'])!=span_hash:
            reasons.append('Observation geometry does not exactly cover the reviewed draft span.')
        outside=obs.get('ownership_evidence',{}).get('outside_surface')
        if outside not in ('identified_predecessor','background'):
            reasons.append('The surface across the cut is not independently identified.')
    refs=review.get('evidence_refs');native_sources=set()
    if not isinstance(refs,list) or not refs:
        reasons.append('Native current/predecessor evidence references are missing.')
    else:
        for ref in refs:
            if (not isinstance(ref,dict) or not isinstance(ref.get('source_id'),str) or ref['source_id'] not in sources or
                    not sources[ref['source_id']].get('sha256') or
                    ref.get('source_sha256')!=sources[ref['source_id']].get('sha256') or
                    ref.get('inspection_scale')!='native' or not isinstance(ref.get('reference'),str) or not ref['reference'].strip()):
                reasons.append('A native evidence reference is incomplete or has a stale source hash.')
            else:native_sources.add(ref['source_id'])
    prior=obs.get('ownership_evidence',{}).get('predecessor_source_id') if obs else None
    if source_id not in native_sources or prior not in native_sources:
        reasons.append('Both current and ownership-comparison native sources must be cited.')
    result['reasons']=list(dict.fromkeys(reasons))
    result['eligible']=not reasons
    if result['eligible']:
        result.update(points_native=deepcopy(points),source_id=source_id,source_sha256=expected,
                      observation_id=obs['id'],evidence_refs=deepcopy(refs),historical_contact_established=False)
    return result


def transform_points(points, matrix):
    """Apply an explicit homography; refuse singular matrices and projective poles.

    Returns a NumPy array. This primitive does not know the source frame: use
    ``EdgeAtlas.map_to_source`` for provenance-checked observation transfers.
    """
    p, m = _points(points, minimum=1), _matrix(matrix)
    homogeneous = np.column_stack([p, np.ones(len(p))])
    q = homogeneous @ m.T
    # Relative to the terms in the denominator, rather than the homography's
    # arbitrary scale. A segment crossing a projective pole is invalid too.
    scale = np.maximum(np.abs(homogeneous) @ np.abs(m[2]), np.finfo(float).tiny)
    if np.any(np.abs(q[:, 2]) <= 1e-12 * scale) or np.any(q[1:, 2] * q[:-1, 2] < 0):
        raise EdgeDataError('matrix maps a point or polyline segment through a projective pole')
    out = q[:, :2] / q[:, 2, None]
    if not np.isfinite(out).all():
        raise EdgeDataError('matrix produced nonfinite points')
    return out


def _validate_contour_review(row, sources):
    """Check evidence structure, never certify the image interpretation.

    Frozen MSI and legacy products predate this opt-in review contract. Newly
    inspected contours can adopt it without rewriting their original evidence.
    """
    contract = row.get('review_contract')
    if contract is None:
        return
    rid = row['id']
    if contract != REVIEW_CONTRACT:
        raise EdgeDataError(f'{rid}/review_contract: unknown contract {contract!r}')
    if row['status'] != 'reviewed':
        return
    if row['kind'] not in ('visible_edge', 'stack_edge') or row['edge'] == 'mark':
        raise EdgeDataError(f'{rid}: reviewed contour contract requires visible_edge or stack_edge geometry')
    if row.get('visibility') != 'visible':
        raise EdgeDataError(f'{rid}/visibility: reviewed contour must be explicitly visible')
    role = 'visible_binding_entry' if row['edge'] == 'fold' else 'visible_cut_contour'
    if row.get('boundary_role') != role:
        raise EdgeDataError(f'{rid}/boundary_role: expected {role}')
    if row['edge'] == 'fold' and row.get('concealed_extent_known') is not False:
        raise EdgeDataError(f'{rid}: binding entry cannot assert a known concealed physical extent')
    evidence = row.get('ownership_evidence')
    if not isinstance(evidence, dict):
        raise EdgeDataError(f'{rid}/ownership_evidence: reviewed contours require ownership evidence')
    prior = evidence.get('predecessor_source_id')
    if prior not in sources or prior == row['source_id']:
        raise EdgeDataError(f'{rid}/ownership_evidence: predecessor must be another known source')
    if not isinstance(evidence.get('basis'), str) or not evidence['basis'].strip():
        raise EdgeDataError(f'{rid}/ownership_evidence/basis: explain the visual ownership evidence')
    outside = evidence.get('outside_surface')
    if outside not in OUTSIDE_SURFACES:
        raise EdgeDataError(f'{rid}/outside_surface: expected one of {OUTSIDE_SURFACES}')
    if row['edge'] == 'fold' and outside not in ('facing_leaf', 'binding'):
        raise EdgeDataError(f'{rid}: gutter exterior must identify facing_leaf or binding, not assume predecessor ownership')
    checks = evidence.get('span_checks')
    points = np.asarray(row['points'], dtype=float)
    if not isinstance(checks, list) or len(checks) != len(points) - 1:
        raise EdgeDataError(f'{rid}/span_checks: every interpolated span needs one ownership check')
    seen = set()
    source = sources[row['source_id']]
    for check in checks:
        if not isinstance(check, dict):
            raise EdgeDataError(f'{rid}/span_checks: expected objects')
        i = check.get('segment_index')
        if isinstance(i, bool) or not isinstance(i, int) or i in seen or not 0 <= i < len(points) - 1:
            raise EdgeDataError(f'{rid}/span_checks: segment_index must cover each span exactly once')
        seen.add(i)
        pair = _points([check.get('inside_point'), check.get('outside_point')], f'{rid}/span {i}')
        _within(pair, source, f'{rid}/span {i}')
        start, end = points[i:i + 2]
        direction = end - start
        length2 = float(direction @ direction)
        if length2 <= 1e-12:
            raise EdgeDataError(f'{rid}/span {i}: zero-length contour span')
        offsets = pair - start
        along = offsets @ direction / length2
        signed = direction[0] * offsets[:, 1] - direction[1] * offsets[:, 0]
        if np.any(along < -1e-7) or np.any(along > 1 + 1e-7):
            raise EdgeDataError(f'{rid}/span {i}: ownership check points must project onto this span')
        if signed[0] * signed[1] >= 0 or np.min(np.abs(signed)) <= 1e-7 * np.sqrt(length2):
            raise EdgeDataError(f'{rid}/span {i}: inside/outside evidence must straddle the contour')


def _outer_patch_clearance(points, box, side):
    """Exact signed clearance of a rectangle from a piecewise-linear outer edge.

    No sampling grid can miss a short inward/outward vertex: extrema are taken
    over every vertex in the box's y span and interpolated interval endpoints.
    Positive means the entire patch is outside the foreground contour.
    """
    p = _points(points)
    b = _bounds(box, 'matched exposed patch')
    if np.all(np.diff(p[:, 1]) < 0):
        p = p[::-1]
    if not np.all(np.diff(p[:, 1]) > 0):
        raise EdgeDataError('matched exposed patch requires an outer contour strictly monotone in y')
    if p[0, 1] > b[1] or p[-1, 1] < b[3]:
        raise EdgeDataError('outer contour must cover the whole matched exposed patch height; no extrapolation')
    x = np.r_[np.interp([b[1], b[3]], p[:, 1], p[:, 0]), p[(p[:, 1] > b[1]) & (p[:, 1] < b[3]), 0]]
    if side == 'r':
        return float(b[0] - np.max(x))
    if side == 'v':
        return float(np.min(x) - b[2])
    raise EdgeDataError('matched exposed patch needs an identified recto or verso outer-edge orientation')


def _validate_matched_exposed_patch(row, sources):
    evidence = row.get('ownership_evidence')
    if not isinstance(evidence, dict) or 'matched_exposed_patch' not in evidence:
        return
    rid = row['id']
    witness = evidence['matched_exposed_patch']
    if not isinstance(witness, dict):
        raise EdgeDataError(f'{rid}/matched_exposed_patch: expected an evidence object')
    previous = witness.get('previous_source_id')
    current = witness.get('current_source_id')
    if current != row['source_id'] or previous != evidence.get('predecessor_source_id') or previous not in sources or previous == current:
        raise EdgeDataError(f'{rid}/matched_exposed_patch: current/predecessor source identity mismatch')
    for prefix, sid in (('previous', previous), ('current', current)):
        expected = sources[sid].get('sha256')
        if not expected or witness.get(prefix + '_source_sha256') != expected:
            raise EdgeDataError(f'{rid}/matched_exposed_patch: {prefix} source hash differs from current bundle')
        b = _bounds(witness.get(prefix + '_box'), f'{rid}/{prefix}_box')
        _within(np.array([b[:2], b[2:]]), sources[sid], f'{rid}/{prefix}_box')
    ncc = witness.get('ncc')
    if isinstance(ncc, bool) or not isinstance(ncc, (int, float)) or not np.isfinite(ncc) or not .85 <= ncc <= 1:
        raise EdgeDataError(f'{rid}/matched_exposed_patch: requires finite NCC in [0.85, 1]')
    face = re.fullmatch(r'f\d+([rv])\d*', row.get('folio') or '')
    if row['edge'] != 'outer' or row['kind'] != 'visible_edge' or face is None:
        raise EdgeDataError(f'{rid}/matched_exposed_patch: requires an identified recto/verso visible outer contour')
    if evidence.get('outside_surface') != 'identified_predecessor':
        raise EdgeDataError(f'{rid}/matched_exposed_patch: outside surface must be the identified predecessor')
    clearance = _outer_patch_clearance(row['points'], witness['current_box'], face[1])
    if clearance <= 0:
        raise EdgeDataError(f'{rid}/matched_exposed_patch: entire patch must be outside foreground contour; computed clearance {clearance:.6g} px')


def _outline_surfaces(rows, sources, adjacent, ids):
    """Yield geometry records without assigning unidentified surfaces a folio.

    Source-level component containers stay intact in the public bundle. These
    temporary records only reuse the ordinary geometry/provenance validator.
    """
    for row in rows:
        if not isinstance(row,dict) or 'components' not in row:
            yield row
            continue
        rid,sid=row.get('id'),row.get('source_id')
        if not isinstance(rid,str) or not rid or rid in ids:
            raise EdgeDataError(f'outline_models: missing or duplicate id {rid!r}')
        ids.add(rid)
        if sid not in sources:
            raise EdgeDataError(f'{rid}: current and predecessor must be known sources')
        components=row['components']
        if not isinstance(components,list) or not components:
            raise EdgeDataError(f'{rid}/components: expected nonempty surface list')
        if not isinstance(row.get('catalog_label'),str) or not row['catalog_label'].strip():
            raise EdgeDataError(f'{rid}: component container needs a catalog label')
        if row.get('status') not in STATUSES or row.get('model_status',row['status'])!=row['status']:
            raise EdgeDataError(f'{rid}: expected consistent reviewed or provisional model status')
        if row.get('evidence',{}).get('review_withdrawn'):
            raise EdgeDataError(f'{rid}: rejected outline must stay outside the published model table')
        priors=row.get('predecessors_by_sequence')
        hashes=row.get('predecessor_sha256_by_sequence')
        if not isinstance(priors,dict) or not priors or not isinstance(hashes,dict) or set(priors)!=set(hashes):
            raise EdgeDataError(f'{rid}: component container needs predecessor sources and hashes by sequence')
        for seq,prior in priors.items():
            if prior not in sources or seq not in adjacent.get((prior,sid),set()):
                raise EdgeDataError(f'{rid}: predecessor must be the immediate prior capture in a cover-anchored sequence')
            if not sources[prior].get('sha256') or hashes[seq]!=sources[prior]['sha256']:
                raise EdgeDataError(f'{rid}: predecessor source hash differs from current bundle')
        seq=next(iter(priors))
        if row.get('predecessor_source_id') is not None:
            seq=row.get('sequence_id',next((k for k,v in priors.items() if v==row['predecessor_source_id']),None))
            if seq not in priors or priors[seq]!=row['predecessor_source_id']:
                raise EdgeDataError(f'{rid}: single predecessor alias differs from component sequence lineage')
            for key in ('previous_source_sha256','predecessor_sha256'):
                if key in row and row[key]!=hashes[seq]:
                    raise EdgeDataError(f'{rid}: predecessor source hash differs from current bundle')
        if len(components)>1 and any(key in row for key in ('points_native','edges')):
            raise EdgeDataError(f'{rid}: multiple surfaces cannot have a source-level ring or edges')
        for component in components:
            if not isinstance(component,dict):
                raise EdgeDataError(f'{rid}/components: expected surface objects')
            folio,ownership=component.get('folio'),component.get('ownership_status')
            if ownership=='catalog_face_identified':
                if not isinstance(folio,str) or not folio:
                    raise EdgeDataError(f'{rid}: identified component needs an explicit folio')
            elif ownership=='connected_visible_surface_catalog_group_only':
                if folio is not None:
                    raise EdgeDataError(f'{rid}: unknown component ownership must keep folio null')
            else:
                raise EdgeDataError(f'{rid}: component needs explicit supported ownership_status')
            if not isinstance(component.get('label'),str) or not component['label'].strip():
                raise EdgeDataError(f'{rid}: component needs a visible surface label')
            if component.get('closed') is not True or component.get('status') not in STATUSES:
                raise EdgeDataError(f'{rid}: component must be closed with explicit model status')
            if row['status']=='reviewed' and component['status']!='reviewed':
                raise EdgeDataError(f'{rid}: reviewed container cannot promote a provisional component')
            for key in ('source_id','native_size','frame','warp','source_sha256'):
                if key in component and component[key]!=row.get(key,{'frame':'image','warp':'recorded'}.get(key)):
                    raise EdgeDataError(f'{rid}/{key}: component must use its source container frame')
            if len(components)==1:
                for key in ('points_native','edges','coverage'):
                    if key in row and row[key]!=component.get(key):
                        raise EdgeDataError(f'{rid}: singleton source geometry must match its component')
            merged={**row,**component,'folio':folio or row['catalog_label'],
                    'predecessor_source_id':priors[seq],'previous_source_sha256':hashes[seq],
                    'sequence_id':seq,'evidence':{**row.get('evidence',{}),**component.get('evidence',{})}}
            yield merged


def _validate_outline_models(bundle, ids):
    """Validate complete modeled footprints without promoting them to observations.

    Segment multisets make ring/side consistency linear in vertex count. This
    checks the representation, not polygon simplicity or image ownership.
    """
    rows=bundle.get('outline_models', [])
    if not isinstance(rows,list):
        raise EdgeDataError('outline_models: expected a list')
    sources=bundle['sources']
    adjacent={}
    for seqid,seq in bundle.get('sequences',{}).items():
        if seq['anchor_source_ids']:
            order=seq['anchor_source_ids']+seq['source_ids']
            for pair in zip(order,order[1:]):
                adjacent.setdefault(pair,set()).add(seqid)
    for row in _outline_surfaces(rows,sources,adjacent,ids):
        if not isinstance(row,dict):
            raise EdgeDataError('outline_models: every item must be an object')
        rid=row.get('id')
        if not isinstance(rid,str) or not rid or rid in ids:
            raise EdgeDataError(f'outline_models: missing or duplicate id {rid!r}')
        ids.add(rid)
        sid,prior=row.get('source_id'),row.get('predecessor_source_id')
        if sid not in sources or prior not in sources:
            raise EdgeDataError(f'{rid}: current and predecessor must be known sources')
        seqs=adjacent.get((prior,sid),set())
        if not seqs or (row.get('sequence_id') is not None and row['sequence_id'] not in seqs):
            raise EdgeDataError(f'{rid}: predecessor must be the immediate prior capture in a cover-anchored sequence')
        if row.get('frame','image')!='image' or row.get('warp','recorded')!='recorded':
            raise EdgeDataError(f'{rid}: outline requires source frame=image, warp=recorded')
        s=sources[sid]
        if row.get('native_size')!=[s['width'],s['height']]:
            raise EdgeDataError(f'{rid}/native_size: must match the named source raster dimensions')
        if not isinstance(row.get('folio'),str) or not row['folio']:
            raise EdgeDataError(f'{rid}/folio: expected the identified face name')
        statuses=[row[k] for k in ('status','model_status') if k in row]
        if not statuses or any(v not in STATUSES for v in statuses) or len(set(statuses))!=1:
            raise EdgeDataError(f'{rid}/status: expected consistent reviewed or provisional model status')
        evidence=row.get('evidence') if isinstance(row.get('evidence'),dict) else {}
        if evidence.get('review_withdrawn'):
            raise EdgeDataError(f'{rid}: rejected outline must stay outside the published model table')
        for source_id,values,label in [
                (sid,[row.get('source_sha256'),evidence.get('source_sha256')],'current'),
                (prior,[row.get('previous_source_sha256'),row.get('predecessor_sha256'),
                        evidence.get('predecessor_sha256')],'predecessor')]:
            values=[v for v in values if v is not None]
            expected=sources[source_id].get('sha256')
            if not expected or not values or any(v!=expected for v in values):
                raise EdgeDataError(f'{rid}: {label} source hash missing or differs from current bundle')
        ring=_points(row.get('points_native'),rid,minimum=5)
        _within(ring,s,rid)
        if not np.allclose(ring[0],ring[-1],rtol=0,atol=1e-3):
            raise EdgeDataError(f'{rid}: outline ring must be explicitly closed')
        if abs(np.sum(ring[:-1,0]*ring[1:,1]-ring[1:,0]*ring[:-1,1]))<=1e-6:
            raise EdgeDataError(f'{rid}: outline ring must enclose a nonzero area')
        edges=row.get('edges')
        if not isinstance(edges,dict) or set(edges)!=set(('top','bottom','outer','fold')):
            raise EdgeDataError(f'{rid}: whole outline requires exactly four sides: top, bottom, outer, fold')
        corners=[]
        side_paths=[]
        # Quantization matches the exported source-coordinate precision. Side
        # direction and the ring's starting vertex do not affect equivalence.
        def segments(points):
            points=points.copy()
            # The exported sides can round a shared endpoint differently by
            # one final decimal. Canonicalize only these four corner clusters.
            for corner,target in zip(c,corner_targets):
                points[np.max(np.abs(points-corner),axis=1)<=1e-3]=target
            q=[tuple(p) for p in np.round(points,3)]
            return Counter(tuple(sorted((a,b))) for a,b in zip(q,q[1:]) if a!=b)
        any_uncertain=False
        for name,edge in edges.items():
            if not isinstance(edge,dict) or edge.get('status') not in (*STATUSES,'occluded','modeled'):
                raise EdgeDataError(f'{rid}/{name}: expected side object with explicit status')
            p=_points(edge.get('points_native'),f'{rid}/{name}')
            _within(p,s,f'{rid}/{name}')
            corners.extend([p[0],p[-1]])
            side_paths.append(p)
            if not isinstance(edge.get('reason'),str) or not edge['reason'].strip():
                raise EdgeDataError(f'{rid}/{name}: explain the observed or modeled side')
            role=edge.get('boundary_role')
            roles={'visible_binding_entry','visible_cut_contour','image_crop',
                   'visible_folded_surface_limit','inferred_occluded_contour','mixed_surface_boundary'}
            if role is not None and role not in roles:
                raise EdgeDataError(f'{rid}/{name}: unknown boundary_role')
            role_spans=edge.get('role_spans',[])
            if not isinstance(role_spans,list):
                raise EdgeDataError(f'{rid}/{name}: role_spans must be a list')
            end=0
            for span in role_spans:
                if (not isinstance(span,dict) or any(isinstance(span.get(k),bool) or not isinstance(span.get(k),int) for k in ('start','end')) or
                        span['start']!=end or not end<span['end']<len(p) or
                        span.get('boundary_role') not in roles-{'mixed_surface_boundary'} or
                        not isinstance(span.get('reason'),str) or not span['reason'].strip()):
                    raise EdgeDataError(f'{rid}/{name}: role_spans need contiguous indexes, a boundary role and a reason')
                end=span['end']
            if (role=='mixed_surface_boundary') != bool(role_spans) or (role_spans and end!=len(p)-1):
                raise EdgeDataError(f'{rid}/{name}: mixed boundary role_spans must cover the entire side')
            if row.get('physical_perimeter_complete') is True and role not in (None,'visible_cut_contour'):
                raise EdgeDataError(f'{rid}/{name}: crop, fold or concealed limits cannot claim a complete physical cut perimeter')
            any_uncertain |= role in ('image_crop','visible_folded_surface_limit','inferred_occluded_contour') or any(
                span['boundary_role'] in ('image_crop','visible_folded_surface_limit','inferred_occluded_contour') for span in role_spans)
            if name=='fold' and edge.get('concealed_extent_known') is True:
                raise EdgeDataError(f'{rid}/fold: binding entry cannot assert a known concealed cut')
            bands=edge.get('uncertainty_bands_native',[])
            if not isinstance(bands,list):
                raise EdgeDataError(f'{rid}/{name}: uncertainty_bands_native must be a list')
            if not bands and edge.get('uncertainty_band_native') is not None:
                bands=[edge['uncertainty_band_native']]
            for band in bands:
                if not isinstance(band,dict) or not isinstance(band.get('reason'),str) or not band['reason'].strip():
                    raise EdgeDataError(f'{rid}/{name}: uncertainty band needs a reason')
                bp=_points(band.get('points'),f'{rid}/{name}/uncertainty_band_native',minimum=4)
                _within(bp,s,f'{rid}/{name}/uncertainty_band_native')
                if not np.allclose(bp[0],bp[-1],rtol=0,atol=1e-3):
                    raise EdgeDataError(f'{rid}/{name}: uncertainty band must be closed')
                any_uncertain=True
            spans=edge.get('uncertain_spans',[])
            if not isinstance(spans,list):
                raise EdgeDataError(f'{rid}/{name}/uncertain_spans: expected a list')
            end=-1
            for span in spans:
                if not isinstance(span,dict):
                    raise EdgeDataError(f'{rid}/{name}: uncertain span must be an object')
                start,stop=span.get('start'),span.get('end')
                if (any(isinstance(v,bool) or not isinstance(v,int) for v in (start,stop)) or
                        not 0<=start<stop<len(p) or start<end):
                    raise EdgeDataError(f'{rid}/{name}: uncertain span indexes must be ordered, nonoverlapping and within the side')
                if not isinstance(span.get('reason'),str) or not span['reason'].strip():
                    raise EdgeDataError(f'{rid}/{name}: uncertain span needs a reason')
                end=stop
            any_uncertain |= bool(spans) or edge['status'] in ('occluded','modeled')
        c=np.asarray(corners)
        counts=(np.max(np.abs(c[:,None,:]-c[None,:,:]),axis=2)<=1e-3).sum(axis=1)
        if not np.all(counts==2):
            raise EdgeDataError(f'{rid}: four sides must share exactly four corner endpoints')
        corner_targets=np.asarray([c[np.max(np.abs(c-corner),axis=1)<=1e-3].mean(axis=0) for corner in c])
        edge_segments=Counter()
        for p in side_paths:
            edge_segments.update(segments(p))
        if segments(ring)!=edge_segments:
            raise EdgeDataError(f'{rid}: closed ring must contain exactly the four side paths at 0.001-pixel precision')
        coverage=row.get('coverage')
        if not isinstance(coverage,dict) or coverage.get('modeled_perimeter_fraction')!=1:
            raise EdgeDataError(f'{rid}/coverage: complete model must report modeled_perimeter_fraction=1')
        reviewed=coverage.get('visible_reviewed_fraction')
        if reviewed is not None and (isinstance(reviewed,bool) or not isinstance(reviewed,(float,int)) or
                                     not np.isfinite(reviewed) or not 0<=reviewed<=1):
            raise EdgeDataError(f'{rid}/coverage: visible_reviewed_fraction must be null or in [0,1]')
        if any_uncertain and reviewed==1:
            raise EdgeDataError(f'{rid}/coverage: modeled or uncertain spans cannot claim fully visible reviewed coverage')
        folds=row.get('internal_fold_lines',[])
        if not isinstance(folds,list):
            raise EdgeDataError(f'{rid}: internal_fold_lines must be a list')
        for fold in folds:
            if not isinstance(fold,dict) or fold.get('role')!='internal_fold_not_cut':
                raise EdgeDataError(f'{rid}: internal fold must be explicitly distinguished from a cut')
            _within(_points(fold.get('points_native'),f'{rid}/internal_fold'),s,f'{rid}/internal_fold')


def _validate_layers(bundle,ids):
    rows=bundle.get('layer_observations',[])
    if not isinstance(rows,list):raise EdgeDataError('layer_observations: expected a list')
    sources=bundle['sources'];sequences=bundle.get('sequences',{})
    registrations={r['id']:r for r in bundle.get('registrations',[])}
    transitions={r['id']:r for r in bundle.get('transitions',[])}
    for row in rows:
        if not isinstance(row,dict):raise EdgeDataError('layer_observations: expected objects')
        rid=row.get('id')
        if not isinstance(rid,str) or not rid or rid in ids:
            raise EdgeDataError(f'layer_observations: missing or duplicate id {rid!r}')
        ids.add(rid)
        sid,origin=row.get('source_id'),row.get('origin_source_id')
        if sid not in sources or origin not in sources or sid==origin:
            raise EdgeDataError(f'{rid}: layer needs distinct known origin and current sources')
        if row.get('frame')!='image' or row.get('warp')!='recorded':
            raise EdgeDataError(f'{rid}: layer requires frame=image, warp=recorded')
        folio=row.get('folio')
        if not isinstance(folio,str) or not folio:raise EdgeDataError(f'{rid}: layer needs an owning folio')
        label=sources[origin].get('label','')
        if re.fullmatch(r'\d+[rv]\d*',label) and folio!='f'+label:
            raise EdgeDataError(f'{rid}: owning folio differs from the identified origin photograph')
        for key,source in [('source_sha256',sid),('origin_source_sha256',origin)]:
            if not sources[source].get('sha256') or row.get(key)!=sources[source]['sha256']:
                raise EdgeDataError(f'{rid}/{key}: source hash differs from current bundle')
        if row.get('status') not in STATUSES or row.get('identity_status') not in ('verified','provisional') or row.get('visibility_status') not in ('verified','provisional'):
            raise EdgeDataError(f'{rid}: invalid layer review, identity or visibility status')
        visible=row.get('visibility')
        if visible not in ('visible','occluded','unobserved'):raise EdgeDataError(f'{rid}: invalid layer visibility')
        kind=row.get('kind')
        if kind not in ('visible_layer_edge','exposed_surface','tracking_state'):
            raise EdgeDataError(f'{rid}: invalid layer kind')
        if not isinstance(row.get('reason'),str) or not row['reason'].strip():
            raise EdgeDataError(f'{rid}: layer needs an evidence or tracking-state reason')
        if visible!='visible' and kind!='tracking_state':
            raise EdgeDataError(f'{rid}: unobserved/occluded layer cannot expose drawable geometry')
        if kind=='visible_layer_edge':
            if row.get('edge') not in ('top','bottom','outer','fold'):
                raise EdgeDataError(f'{rid}: visible layer edge needs an edge name')
            _within(_points(row.get('points_native'),rid),sources[sid],rid)
        elif row.get('points_native')!=[]:
            raise EdgeDataError(f'{rid}: surface patches and tracking states cannot invent edge geometry')
        lineage=row.get('lineage')
        if not isinstance(lineage,dict) or lineage.get('sequence_id') not in sequences:
            raise EdgeDataError(f'{rid}: layer needs a known ordered capture lineage')
        seq=sequences[lineage['sequence_id']];order=seq['anchor_source_ids']+seq['source_ids']
        path=lineage.get('source_ids')
        if (not isinstance(path,list) or len(path)<2 or path[0]!=origin or path[-1]!=sid or
                any(s not in order for s in path)):
            raise EdgeDataError(f'{rid}: lineage must run from owning origin to current source')
        positions=[order.index(s) for s in path]
        if any(b<=a for a,b in zip(positions,positions[1:])):
            raise EdgeDataError(f'{rid}: lineage runs backwards or repeats a capture')
        complete=lineage.get('registration_chain_complete')
        if not isinstance(complete,bool) or not isinstance(lineage.get('local_identity_only'),bool) or not isinstance(lineage.get('cover_chain_complete'),bool):
            raise EdgeDataError(f'{rid}: lineage completeness flags must be explicit booleans')
        regs=lineage.get('registration_ids');tids=lineage.get('transition_ids')
        if not isinstance(regs,list) or not isinstance(tids,list) or len(tids)!=len(regs):
            raise EdgeDataError(f'{rid}: lineage needs parallel registration and transition references')
        if complete and (len(regs)!=len(path)-1 or any(b!=a+1 for a,b in zip(positions,positions[1:]))):
            raise EdgeDataError(f'{rid}: complete registration lineage cannot skip a capture or transform')
        if not complete and not lineage['local_identity_only']:
            raise EdgeDataError(f'{rid}: broken lineage must declare local identity only')
        for i,regid in enumerate(regs):
            reg=registrations.get(regid)
            if i>=len(path)-1 or reg is None or (reg['from_source_id'],reg['to_source_id'])!=(path[i],path[i+1]):
                raise EdgeDataError(f'{rid}: lineage registration has wrong source direction')
            if tids[i] is not None:
                t=transitions.get(tids[i])
                if t is None or (t['from_source_id'],t['to_source_id'])!=(path[i],path[i+1]):
                    raise EdgeDataError(f'{rid}: lineage transition has wrong source direction')
        if lineage['cover_chain_complete']:
            prefix=order[:positions[-1]+1]
            pairs={(t['from_source_id'],t['to_source_id']):t for t in transitions.values()}
            if not seq['anchor_source_ids'] or any(not pairs.get((a,b),{}).get('identity_chain_verified') for a,b in zip(prefix,prefix[1:])):
                raise EdgeDataError(f'{rid}: complete cover identity chain is not established')
        evidence=row.get('evidence')
        if not isinstance(evidence,dict):raise EdgeDataError(f'{rid}: layer needs an evidence object')
        candidate=evidence.get('method')=='automatic_surface_correspondence'
        if candidate and (visible!='unobserved' or kind!='tracking_state' or
                          evidence.get('current_outline_available') is not False or
                          evidence.get('foreground_ownership_not_checked') is not True):
            raise EdgeDataError(f'{rid}: surface correspondence without current cut must remain unobserved with unchecked foreground ownership')
        if visible=='occluded' and not (row['status']=='reviewed' and row['visibility_status']=='verified' and
                                       evidence.get('method')=='reviewed_occlusion' and evidence.get('visual_review_basis')):
            raise EdgeDataError(f'{rid}: occluded requires positive reviewed occlusion evidence; failed matching is unobserved')
        if visible!='visible' and not candidate:continue
        patches=evidence.get('candidate_patches' if candidate else 'patches')
        if not isinstance(patches,list) or not patches:raise EdgeDataError(f'{rid}: visible layer needs local image patch support')
        manual=evidence.get('method')=='reviewed_patch_witness'
        if manual and not (row['status']=='reviewed' and row['identity_status']=='verified' and row['visibility_status']=='verified' and
                           isinstance(evidence.get('visual_review_basis'),str) and evidence['visual_review_basis'].strip()):
            raise EdgeDataError(f'{rid}: manual layer witness needs explicit verified visual review')
        if not manual and (evidence.get('method') not in ('automatic_local_texture','automatic_surface_correspondence') or row['status']!='provisional' or
                           row['identity_status']!='provisional' or row['visibility_status']!='provisional'):
            raise EdgeDataError(f'{rid}: automatic image matches must remain provisional')
        if not manual and row.get('origin_ownership_basis') not in ('inspected_outline','reviewed_native_patch'):
            raise EdgeDataError(f'{rid}: automatic named layer requires inspected physical ownership, not source-photo identity')
        if not manual and kind=='visible_layer_edge' and row['origin_ownership_basis']!='inspected_outline':
            raise EdgeDataError(f'{rid}: a reviewed surface patch alone cannot establish a physical layer edge')
        for patch in patches:
            if not isinstance(patch,dict):raise EdgeDataError(f'{rid}: patch must be an object')
            for boxkey,source in [('origin_box',origin),('current_box',sid)]:
                b=_bounds(patch.get(boxkey),f'{rid}/{boxkey}')
                _within(np.array([b[:2],b[2:]]),sources[source],f'{rid}/{boxkey}')
            match=patch.get('match_source_id',origin)
            if match not in path[:-1]:raise EdgeDataError(f'{rid}: patch match source is outside earlier lineage')
            if match!=origin or patch.get('match_box') is not None:
                b=_bounds(patch.get('match_box'),f'{rid}/match_box')
                _within(np.array([b[:2],b[2:]]),sources[match],f'{rid}/match_box')
                if patch.get('match_source_sha256')!=sources[match].get('sha256'):
                    raise EdgeDataError(f'{rid}: patch intermediate source hash differs')
            ncc=patch.get('ncc')
            if isinstance(ncc,bool) or not isinstance(ncc,(int,float)) or not np.isfinite(ncc) or not -1<=ncc<=1:
                raise EdgeDataError(f'{rid}: patch NCC must be finite in [-1,1]')
            if manual:
                if ncc<.92 and not (isinstance(evidence.get('threshold_override_reason'),str) and evidence['threshold_override_reason'].strip()):
                    raise EdgeDataError(f'{rid}: below-threshold reviewed patch needs an explicit visual-review override reason')
                continue
            second,reverse=patch.get('second_best_ncc'),patch.get('reverse_error_px')
            if (ncc<.92 or isinstance(second,bool) or not isinstance(second,(int,float)) or not np.isfinite(second) or
                    not -1<=second<=1 or ncc-second<.06 or isinstance(reverse,bool) or not isinstance(reverse,(int,float)) or
                    not np.isfinite(reverse) or not 0<=reverse<=2):
                raise EdgeDataError(f'{rid}: automatic patch fails NCC, distractor or reverse-match gate')
            if candidate:
                foreground_valid=(patch.get('current_foreground_fraction') is None and
                    patch.get('current_outline_available') is False and patch.get('foreground_ownership_not_checked') is True)
            else:
                foreground_valid=patch.get('current_foreground_fraction')==0
            if (patch.get('holder_excluded') is not True or not foreground_valid or
                    not isinstance(patch.get('origin_foreground_fraction'),(int,float)) or patch['origin_foreground_fraction']<.995):
                raise EdgeDataError(f'{rid}: automatic visible patch needs holder exclusion and explicit foreground ownership checks')


def validate(bundle):
    """Validate schema, source frames, polylines and transform references; return None.

    Coordinates may touch x=width or y=height (continuous image boundaries).
    ``reviewed`` means a recorded visual review, which may be by an AI model;
    it is not a claim of human certification or exact physical dimensions.
    """
    if not isinstance(bundle, dict) or bundle.get('schema_version') != SCHEMA_VERSION:
        raise EdgeDataError(f'expected schema_version {SCHEMA_VERSION}')
    sources = bundle.get('sources')
    if not isinstance(sources, dict) or not sources:
        raise EdgeDataError('sources: expected a nonempty object keyed by source ID')
    for sid, s in sources.items():
        if not isinstance(s, dict) or s.get('id') != sid:
            raise EdgeDataError(f'sources/{sid}: id must match its key')
        if s.get('frame') != 'image' or s.get('warp') != 'recorded':
            raise EdgeDataError(f'sources/{sid}: requires frame=image, warp=recorded')
        for dim in ('width', 'height'):
            v = s.get(dim)
            if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                raise EdgeDataError(f'sources/{sid}/{dim}: requires a positive integer')
    ids = set()
    for table in ('observations', 'calibrations', 'registrations'):
        rows = bundle.get(table, [])
        if not isinstance(rows, list):
            raise EdgeDataError(f'{table}: expected a list')
        for row in rows:
            if not isinstance(row, dict):
                raise EdgeDataError(f'{table}: every item must be an object')
            rid = row.get('id')
            if not isinstance(rid, str) or not rid or rid in ids:
                raise EdgeDataError(f'{table}: missing or duplicate id {rid!r}')
            ids.add(rid)
            if table == 'registrations':
                for field in ('from_source_id', 'to_source_id'):
                    if row.get(field) not in sources:
                        raise EdgeDataError(f'{rid}/{field}: unknown source')
                if row.get('status') not in STATUSES:
                    raise EdgeDataError(f'{rid}/status: expected one of {STATUSES}')
                _matrix(row.get('matrix'), rid)
                continue
            sid = row.get('source_id')
            if sid not in sources:
                raise EdgeDataError(f'{rid}/source_id: unknown source {sid!r}')
            if table == 'calibrations':
                if row.get('kind') != 'ruler_projected':
                    raise EdgeDataError(f'{rid}/kind: expected ruler_projected')
                _matrix(row.get('matrix_px_to_mm'), rid)
                _uncertainty(row.get('uncertainty_mm'), rid)
                continue
            if row.get('edge') not in EDGES or row.get('kind') not in KINDS:
                raise EdgeDataError(f'{rid}: unknown edge or kind')
            if row.get('status') not in STATUSES:
                raise EdgeDataError(f'{rid}/status: expected one of {STATUSES}')
            if row.get('folio') is not None and not isinstance(row['folio'], str):
                raise EdgeDataError(f'{rid}/folio: expected a string or null')
            if not isinstance(row.get('provenance'), dict):
                raise EdgeDataError(f'{rid}/provenance: expected an object')
            _uncertainty(row.get('uncertainty_px'), rid)
            _within(_points(row.get('points'), rid), sources[sid], rid)
            _validate_contour_review(row, sources)
            _validate_matched_exposed_patch(row, sources)
    observations = {r['id']: r for r in bundle.get('observations', [])}
    registrations = {r['id']: r for r in bundle.get('registrations', [])}
    sequences = bundle.get('sequences', {})
    if not isinstance(sequences, dict):
        raise EdgeDataError('sequences: expected an object keyed by sequence ID')
    for seqid, sequence in sequences.items():
        if not isinstance(sequence, dict) or not isinstance(sequence.get('direction'), str) or not sequence['direction']:
            raise EdgeDataError(f'sequences/{seqid}: requires a direction description')
        for field in ('anchor_source_ids', 'source_ids'):
            refs = sequence.get(field)
            if not isinstance(refs, list) or any(sid not in sources for sid in refs):
                raise EdgeDataError(f'sequences/{seqid}/{field}: expected a list of known source IDs')
    transitions = bundle.get('transitions', [])
    if not isinstance(transitions, list):
        raise EdgeDataError('transitions: expected a list')
    transition_ids = set()
    for t in transitions:
        if not isinstance(t, dict):
            raise EdgeDataError('transitions: every item must be an object')
        tid = t.get('id')
        if not isinstance(tid, str) or not tid or tid in ids:
            raise EdgeDataError(f'transitions: missing or duplicate id {tid!r}')
        ids.add(tid)
        transition_ids.add(tid)
        if t.get('sequence_id') not in sequences:
            raise EdgeDataError(f'{tid}/sequence_id: unknown sequence')
        step = t.get('step')
        if isinstance(step, bool) or not isinstance(step, int) or step < 0:
            raise EdgeDataError(f'{tid}/step: expected a nonnegative integer')
        if t.get('status') not in ('reviewed', 'provisional', 'unresolved'):
            raise EdgeDataError(f'{tid}/status: expected reviewed, provisional or unresolved')
        for field in ('from_source_id', 'to_source_id'):
            if t.get(field) not in sources:
                raise EdgeDataError(f'{tid}/{field}: unknown source')
        rid = t.get('registration_id')
        if rid is not None:
            r = registrations.get(rid)
            if r is None or any(r[k] != t[k] for k in ('from_source_id', 'to_source_id')):
                raise EdgeDataError(f'{tid}/registration_id: requires a registration in this transition direction')
        refs = t.get('observation_ids')
        if not isinstance(refs, list) or any(oid not in observations for oid in refs):
            raise EdgeDataError(f'{tid}/observation_ids: expected a list of known observation IDs')
    for oid, obs in observations.items():
        for record in (obs, obs['provenance']):
            for field, target in (('sequence_id', sequences), ('transition_id', transition_ids)):
                if record.get(field) is not None and record[field] not in target:
                    raise EdgeDataError(f'{oid}/{field}: unknown reference')
            predecessors = record.get('predecessor_observation_ids', [])
            if not isinstance(predecessors, list):
                raise EdgeDataError(f'{oid}/predecessor_observation_ids: expected a list')
            predecessor = record.get('predecessor_observation_id')
            if predecessor is not None:
                predecessors = predecessors + [predecessor]
            if any(p not in observations or p == oid for p in predecessors):
                raise EdgeDataError(f'{oid}: predecessor must name another existing observation')
    _validate_outline_models(bundle,ids)
    _validate_layers(bundle,ids)


def load(path=None, *, physical_data=None):
    """Load and validate the shared product, or an explicit JSON/JSON.gz file."""
    from . import physical_profiles
    dataset = physical_profiles.active(physical_data) if path is None or physical_data is not None else None
    path = Path(path) if path is not None else paths.resolve(PRODUCT_KEY)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        bundle = json.load(handle)
    physical_profiles.overlay_outlines(bundle, dataset)
    return EdgeAtlas(bundle, physical_data=dataset)


class EdgeAtlas:
    """Validated edge data; read methods return copies to preserve provenance."""

    def __init__(self, bundle, *, physical_data=None):
        validate(bundle)
        self._physical = physical_data
        self._bundle = deepcopy(bundle)
        self._observations = {r['id']: r for r in self._bundle.get('observations', [])}

    @property
    def bundle(self):
        return deepcopy(self._bundle)

    def mask(self, folio, *, source_id=None, component_id=None, role='envelope_mask'):
        """Look up a verified PNG in the same revision as this atlas."""
        if self._physical is None:
            raise EdgeDataError('Load a physical collection to resolve masks for an explicit atlas')
        return self._physical.mask(folio, source_id=source_id, component_id=component_id, role=role)

    def edges(self, folio, source_id=None, edge=None, reviewed_only=True, kind='visible_edge'):
        """Query one face, keeping separate segments and sources separate.

        ``kind=None`` explicitly includes marks, stack and hidden-edge hypotheses.
        Provisional inherited curves require ``reviewed_only=False``.
        """
        if source_id is not None and source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        if edge is not None and edge not in EDGES:
            raise EdgeDataError(f'unknown edge {edge!r}')
        if kind is not None and kind not in KINDS:
            raise EdgeDataError(f'unknown kind {kind!r}')
        return deepcopy([r for r in self._observations.values()
                         if r.get('folio') == folio and (source_id is None or r['source_id'] == source_id)
                         and (edge is None or r['edge'] == edge)
                         and (not reviewed_only or r['status'] == 'reviewed')
                         and (kind is None or r['kind'] == kind)])

    def _observation(self, observation_id):
        if observation_id not in self._observations:
            raise EdgeDataError(f'unknown observation {observation_id!r}')
        return self._observations[observation_id]

    def outlines(self, folio, source_id=None, reviewed_only=False):
        """Return copies of complete source-specific modeled page footprints.

        Includes explicitly modeled continuations under holding strips. A closed
        outline and ``reviewed`` status do not establish an exact concealed cut.
        These models remain separate from ``edges`` and its gap-preserving data.
        """
        if source_id is not None and source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        def matches(row):
            return folio is not None and (folio in (row.get('folio'),row.get('catalog_label'),self._bundle['sources'][row['source_id']].get('label')) or
                    any(c.get('ownership_status')=='catalog_face_identified' and c.get('folio')==folio
                        for c in row.get('components',[])))
        return deepcopy([r for r in self._bundle.get('outline_models',[])
                         if matches(r) and (source_id is None or r['source_id']==source_id)
                         and (not reviewed_only or r.get('status',r.get('model_status'))=='reviewed')])

    def outline_analysis_eligibility(self, folio, source_id=None, component_id=None):
        """Opt into native cut proof for contact-edge assignment, span by span.

        Complete/reviewed display geometry alone never qualifies. This checks
        explicit proof structure and its source/geometry bindings, not the truth
        of visual interpretation, metrical precision or historical contact.
        Stale optional reviews fail here without hiding the display outlines.
        """
        results=[]
        for row in self.outlines(folio,source_id=source_id):
            for surface in row.get('components',[row]):
                cid=surface['id'] if 'components' in row else None
                if component_id is not None and cid!=component_id:continue
                if 'components' in row and folio not in (row.get('folio'),row.get('catalog_label'),self._bundle['sources'][row['source_id']].get('label')) and surface.get('folio')!=folio:continue
                sid=row['source_id'];reviews=surface.get('contact_edge_reviews',[])
                if not isinstance(reviews,list):
                    checks=[dict(review_id=None,eligible=False,reasons=['contact_edge_reviews must be a list of explicit span reviews.'])]
                else:
                    checks=[_contact_review(surface,sid,r,self._bundle['sources'],self._observations) for r in reviews]
                counts=Counter(c['review_id'] for c in checks)
                for check in checks:
                    if check['review_id'] is not None and counts[check['review_id']]>1:
                        check['eligible']=False;check['reasons'].append('Duplicate review identifier.')
                eligible=[c for c in checks if c['eligible']]
                covered={name:np.zeros(len(edge['points_native'])-1,dtype=bool) for name,edge in surface['edges'].items()}
                for check in eligible:covered[check['edge']][check['start']:check['end']]=True
                complete=all(v.all() for v in covered.values())
                reasons=[]
                if not eligible:reasons.append('No explicit native physical-cut span proof; complete geometry and generic review status do not establish contact-edge eligibility.')
                if not complete:reasons.append('The full outline is not verified for contact-edge assignment; only eligible_spans may be used.')
                if not surface.get('folio') or surface.get('ownership_status') not in (None,'catalog_face_identified'):
                    reasons.append('The owning surface identity is unresolved.')
                reasons.extend(reason for check in checks for reason in check['reasons'])
                results.append(dict(model_id=row['id'],component_id=cid,folio=surface.get('folio'),
                    source_id=sid,source_sha256=self._bundle['sources'][sid].get('sha256'),
                    purpose='contact_edge_assignment',whole_outline_eligible=complete,
                    eligible_spans=eligible,review_results=[{k:v for k,v in c.items() if k not in ('points_native','evidence_refs')} for c in checks],
                    reasons=list(dict.fromkeys(reasons)),historical_contact_established=False))
        return deepcopy(results)

    def layers(self, folio=None, source_id=None, visible_only=True, verified_only=False):
        """Return image-supported earlier-leaf evidence in later photographs.

        ``folio`` is the owning earlier face, ``source_id`` the later photograph.
        A surface-patch match is not automatically a physical cut. Unobserved or
        positively reviewed occluded states require ``visible_only=False``.
        """
        if source_id is not None and source_id not in self._bundle['sources']:
            raise EdgeDataError(f'unknown source {source_id!r}')
        return deepcopy([r for r in self._bundle.get('layer_observations',[])
                         if (folio is None or r['folio']==folio) and (source_id is None or r['source_id']==source_id)
                         and (not visible_only or r['visibility']=='visible')
                         and (not verified_only or (r['identity_status']=='verified' and r['visibility_status']=='verified'))])

    def projected_mm(self, observation_id, calibration_id=None):
        """Map an observation through its own source's ruler calibration.

        The result is distance in the projected ruler plane, not surface length
        on curved parchment. A calibration on another photograph is refused.
        """
        obs = self._observation(observation_id)
        choices = [c for c in self._bundle.get('calibrations', [])
                   if (c['id'] == calibration_id if calibration_id is not None
                       else c['source_id'] == obs['source_id'])]
        if len(choices) != 1:
            raise EdgeDataError('requires one source-specific ruler calibration; supply calibration_id if ambiguous')
        c = choices[0]
        if c['source_id'] != obs['source_id']:
            raise EdgeDataError(f'calibration {c["id"]} belongs to another source')
        return dict(observation_id=observation_id, source_id=obs['source_id'],
                    folio=obs.get('folio'), edge=obs['edge'], kind=obs['kind'], status=obs['status'],
                    frame='ruler_plane_mm', warp='recorded', units='projected_mm',
                    points=transform_points(obs['points'], c['matrix_px_to_mm']).tolist(),
                    calibration=deepcopy(c), source_uncertainty_px=obs.get('uncertainty_px'),
                    surface_distance=False)

    def map_to_source(self, observation_id, registration_id):
        """Transfer using a named, direction-checked registration.

        Transferred geometry is provisional and needs a new visibility review.
        No destination edge identity or visibility follows from a homography.
        Out-of-image transfers are refused rather than silently clipped.
        """
        obs = self._observation(observation_id)
        choices = [r for r in self._bundle.get('registrations', []) if r['id'] == registration_id]
        if len(choices) != 1:
            raise EdgeDataError(f'unknown registration {registration_id!r}')
        reg = choices[0]
        if reg['from_source_id'] != obs['source_id']:
            raise EdgeDataError(f'registration {registration_id} starts in another source')
        p = transform_points(obs['points'], reg['matrix'])
        _within(p, self._bundle['sources'][reg['to_source_id']], observation_id)
        result = deepcopy(obs)
        source_review = {k: result.pop(k) for k in ('review_contract', 'ownership_evidence') if k in result}
        result.update(id=f'{observation_id}@{registration_id}', source_id=reg['to_source_id'],
                      points=p.tolist(), status='provisional', uncertainty_px=None,
                      visibility='unreviewed_after_transfer',
                      provenance=dict(method='registered_transfer', observation_id=observation_id,
                                      registration_id=registration_id, source_provenance=obs['provenance'],
                                      source_review=source_review))
        return result

    def carry_forward(self, observation_id, sequence_id, to_source_id):
        """Carry a reviewed edge through every adjacent transition of a sequence.

        This is accumulated, provisional geometry, not accumulated ownership
        evidence. It cannot start from an unreviewed pairwise candidate, skip a
        missing step, reverse the inspection order, or bridge an unresolved
        transition. A reviewed ``stack_edge`` seed may have an unknown folio.
        """
        obs = self._observation(observation_id)
        if obs['status'] != 'reviewed' or obs['kind'] not in ('visible_edge', 'stack_edge'):
            raise EdgeDataError('carry_forward requires a reviewed visible_edge or stack_edge seed')
        sequence = self._bundle.get('sequences', {}).get(sequence_id)
        if sequence is None:
            raise EdgeDataError(f'unknown sequence {sequence_id!r}')
        ordered = sequence['anchor_source_ids'] + sequence['source_ids']
        if len(ordered) != len(set(ordered)):
            raise EdgeDataError(f'sequence {sequence_id}: repeated source IDs make progression ambiguous')
        if obs['source_id'] not in ordered or to_source_id not in ordered:
            raise EdgeDataError('seed and destination must both belong to the selected sequence')
        start, finish = ordered.index(obs['source_id']), ordered.index(to_source_id)
        if finish <= start:
            raise EdgeDataError('carry_forward destination must be later in the selected sequence')
        registrations = {r['id']: r for r in self._bundle.get('registrations', [])}
        points = np.asarray(obs['points'], dtype=float)
        composed = np.eye(3)
        transition_ids, registration_ids = [], []
        for step in range(start, finish):
            previous, current = ordered[step:step + 2]
            matches = [t for t in self._bundle.get('transitions', [])
                       if t['sequence_id'] == sequence_id and t['step'] == step
                       and t['from_source_id'] == previous and t['to_source_id'] == current]
            if len(matches) != 1:
                raise EdgeDataError(f'sequence {sequence_id} step {step}: missing or ambiguous adjacent transition')
            transition = matches[0]
            if transition['status'] == 'unresolved':
                raise EdgeDataError(f'sequence {sequence_id} step {step}: unresolved transition')
            reg = registrations.get(transition.get('registration_id'))
            if reg is None or reg['from_source_id'] != previous or reg['to_source_id'] != current:
                raise EdgeDataError(f'sequence {sequence_id} step {step}: missing or wrong-direction registration')
            points = transform_points(points, reg['matrix'])
            _within(points, self._bundle['sources'][current], f'{observation_id}, step {step}')
            composed = _matrix(reg['matrix']) @ composed
            composed = composed / np.max(np.abs(composed))
            transition_ids.append(transition['id'])
            registration_ids.append(reg['id'])
        result = deepcopy(obs)
        source_review = {k: result.pop(k) for k in ('review_contract', 'ownership_evidence') if k in result}
        result.update(id=f'{observation_id}@carry:{sequence_id}:{to_source_id}',
                      source_id=to_source_id, points=points.tolist(), status='provisional',
                      uncertainty_px=None, visibility='unknown', identity_chain_verified=False,
                      provenance=dict(method='sequence_carry_forward', sequence_id=sequence_id,
                                      predecessor_observation_id=observation_id,
                                      transition_ids=transition_ids, registration_ids=registration_ids,
                                      composed_matrix=composed.tolist(),
                                      source_provenance=obs['provenance'],
                                      source_review=source_review,
                                      note='Every adjacent transform was used; visibility and ownership require review.'))
        return result


def _bounds(value, label):
    try:
        b = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise EdgeDataError(f'{label}: expected [x0, y0, x1, y1]') from exc
    if b.shape != (4,) or not np.isfinite(b).all() or b[2] <= b[0] or b[3] <= b[1]:
        raise EdgeDataError(f'{label}: expected finite increasing [x0, y0, x1, y1]')
    return b


def _profile(observations, bounds, grid, mirror, allow_provisional, label):
    if not observations:
        raise EdgeDataError(f'{label}: no edge observations')
    for field in ('source_id', 'folio', 'edge'):
        values = {o.get(field) for o in observations}
        if len(values) != 1 or None in values:
            raise EdgeDataError(f'{label}: cannot mix {field} values or use unidentified leaves')
    edge = observations[0]['edge']
    if edge not in ('top', 'bottom', 'outer', 'fold'):
        raise EdgeDataError(f'{label}: profiles require a top, bottom, outer or fold edge')
    b = _bounds(bounds, label)
    along, across = (0, 1) if edge in ('top', 'bottom') else (1, 0)
    segments = []
    for o in observations:
        if o.get('kind') != 'visible_edge':
            raise EdgeDataError(f'{label}: profiles require visible edges, not occluded edges or marks')
        if o.get('status') not in STATUSES or (not allow_provisional and o['status'] != 'reviewed'):
            raise EdgeDataError(f'{label}: provisional edges require allow_provisional=True')
        p = _points(o.get('points'), o.get('id', label)).copy()
        if np.any(p < b[:2] - 1e-7) or np.any(p > b[2:] + 1e-7):
            raise EdgeDataError(f'{label}: points outside explicit comparison bounds')
        if mirror:
            p[:, 0] = b[0] + b[2] - p[:, 0]
        p = (p - b[:2]) / (b[2:] - b[:2])
        if np.all(np.diff(p[:, along]) < 0):
            p = p[::-1]
        if not np.all(np.diff(p[:, along]) > 0):
            raise EdgeDataError(f'{label}: each segment must be strictly monotone along its edge')
        segments.append((p[:, along], p[:, across]))
    segments.sort(key=lambda s: s[0][0])
    for a, c in zip(segments[:-1], segments[1:]):
        if c[0][0] < a[0][-1] - 1e-10:
            raise EdgeDataError(f'{label}: overlapping edge segments need reconciliation before comparison')
        if abs(c[0][0] - a[0][-1]) <= 1e-10 and abs(c[1][0] - a[1][-1]) > 1e-8:
            raise EdgeDataError(f'{label}: touching edge segments disagree at their shared endpoint')
    result = np.full(len(grid), np.nan)
    for t, z in segments:
        inside = (grid >= t[0]) & (grid <= t[-1])
        result[inside] = np.interp(grid[inside], t, z)
    return result


def compare_profiles(observations_a, observations_b, *, bounds_a, bounds_b,
                     mirror_b=False, samples=201, min_coverage=0.5, allow_provisional=False):
    """Compare detrended cut shape on shared normalized support; do not infer order.

    Bounds are explicit [x0,y0,x1,y1] in each photograph, ideally independently
    reviewed leaf extents. Scaling by these bounds discards absolute size.
    Translation and linear tilt are removed on the shared observed support.
    Separate segments retain gaps. Opposite faces require explicit horizontal
    mirroring of B. This comparison does not establish historical contact.
    """
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 5:
        raise EdgeDataError('samples must be an integer of at least 5')
    if isinstance(min_coverage, bool) or not isinstance(min_coverage, (int, float)) or not np.isfinite(min_coverage) or not 0 < min_coverage <= 1:
        raise EdgeDataError('min_coverage must be in (0, 1]')
    grid = np.linspace(0., 1., samples)
    a = _profile(observations_a, bounds_a, grid, False, allow_provisional, 'A')
    b = _profile(observations_b, bounds_b, grid, mirror_b, allow_provisional, 'B')
    if observations_a[0]['edge'] != observations_b[0]['edge']:
        raise EdgeDataError('compare the same anatomical edge on both leaves')
    faces = [re.match(r'^f\d+([rv])\d*$', o[0]['folio']) for o in (observations_a, observations_b)]
    if all(faces) and faces[0][1] != faces[1][1] and not mirror_b:
        raise EdgeDataError('opposite faces require explicit mirror_b=True')
    mask = np.isfinite(a) & np.isfinite(b)
    coverage = float(mask.mean())
    if coverage < min_coverage or mask.sum() < 5:
        raise EdgeDataError(f'common observed coverage {coverage:.3f} is below the required support')
    design = np.column_stack([np.ones(mask.sum()), grid[mask]])
    ar = a[mask] - design @ np.linalg.lstsq(design, a[mask], rcond=None)[0]
    br = b[mask] - design @ np.linalg.lstsq(design, b[mask], rcond=None)[0]
    diff = ar - br
    corr = float(np.corrcoef(ar, br)[0, 1]) if min(ar.std(), br.std()) > 1e-12 else None
    return dict(shape_only=True, historical_contact_established=False,
                units='fraction_of_bounds_height' if observations_a[0]['edge'] in ('top', 'bottom')
                else 'fraction_of_bounds_width', edge=observations_a[0]['edge'],
                folios=[observations_a[0]['folio'], observations_b[0]['folio']],
                source_ids=[observations_a[0]['source_id'], observations_b[0]['source_id']],
                mirror_b=bool(mirror_b), samples=samples, common_samples=int(mask.sum()),
                common_coverage=coverage, coverage_a=float(np.isfinite(a).mean()),
                coverage_b=float(np.isfinite(b).mean()), rms=float(np.sqrt(np.mean(diff ** 2))),
                max_abs=float(np.max(np.abs(diff))), correlation=corr,
                provisional_included=any(o['status'] != 'reviewed' for o in (*observations_a, *observations_b)),
                normalized_positions=grid[mask].tolist(), residual_a=ar.tolist(), residual_b=br.tolist())
