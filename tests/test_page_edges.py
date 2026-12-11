"""Guard source identity, ruler provenance, hidden intervals and cut comparisons."""
from copy import deepcopy
import gzip
import json

import numpy as np
import pytest

from vmsspatial.page_edges import EdgeAtlas, EdgeDataError, compare_profiles, load, transform_points, validate, outline_span_sha256


def observation(oid='edge', source='scan-a', folio='f39r', points=None, **kw):
    row = dict(id=oid, source_id=source, folio=folio, edge='outer', kind='visible_edge',
               status='reviewed', points=points or [[80, 0], [85, 50], [80, 100]],
               uncertainty_px=2, provenance={'method': 'AI visual review'})
    row.update(kw)
    return row


@pytest.fixture
def bundle():
    return dict(schema_version=1,
                sources={sid: dict(id=sid, frame='image', warp='recorded', width=100, height=100)
                         for sid in ('scan-a', 'scan-b')},
                observations=[observation(), observation('candidate', status='provisional'),
                              observation('hidden', kind='occluded_edge'),
                              observation('other', source='scan-b')],
                calibrations=[dict(id='ruler-a', source_id='scan-a', kind='ruler_projected',
                                   matrix_px_to_mm=[[.5, 0, 0], [0, .5, 0], [0, 0, 1]],
                                   uncertainty_mm=None)],
                registrations=[dict(id='half-size', from_source_id='scan-a', to_source_id='scan-b',
                                    status='reviewed', matrix=[[.5, 0, 5], [0, .5, 2], [0, 0, 1]])],
                overlaps=[], sequences={})


def test_load_gzip_and_defaults_do_not_promote_candidates(tmp_path, bundle):
    f = tmp_path / 'edges.json.gz'
    with gzip.open(f, 'wt', encoding='utf-8') as h:
        json.dump(bundle, h)
    atlas = load(f)
    assert [o['id'] for o in atlas.edges('f39r', source_id='scan-a')] == ['edge']
    assert len(atlas.edges('f39r', source_id='scan-a', reviewed_only=False)) == 2
    assert len(atlas.edges('f39r', source_id='scan-a', reviewed_only=False, kind=None)) == 3
    result = atlas.edges('f39r')
    result[0]['points'][0][0] = 0
    assert atlas.edges('f39r')[0]['points'][0][0] == 80


@pytest.mark.parametrize('mutation,match', [
    (lambda b: b['sources']['scan-a'].update(frame='recorded'), 'frame=image'),
    (lambda b: b['sources']['scan-a'].update(warp='flat'), 'warp=recorded'),
    (lambda b: b['sources']['scan-a'].update(width=0), 'positive integer'),
    (lambda b: b['observations'][0].update(source_id='wrong'), 'unknown source'),
    (lambda b: b['observations'][0].update(points=[[101, 0], [10, 10]]), 'outside source'),
    (lambda b: b['observations'][0].update(points=[[float('nan'), 0], [10, 10]]), 'finite'),
    (lambda b: b['observations'][0].update(uncertainty_px=-1), 'nonnegative'),
    (lambda b: b['observations'][0].update(id='candidate'), 'duplicate'),
    (lambda b: b['registrations'][0].update(matrix=[[1, 0, 0], [0, 0, 0], [0, 0, 1]]), 'nonsingular'),
    (lambda b: b['calibrations'][0].update(source_id='wrong'), 'unknown source'),
])
def test_invalid_evidence_is_rejected(bundle, mutation, match):
    mutation(bundle)
    with pytest.raises(EdgeDataError, match=match):
        validate(bundle)


def test_image_boundary_coordinates_are_allowed(bundle):
    bundle['observations'][0]['points'] = [[0, 0], [100, 100]]
    validate(bundle)


def test_projective_poles_are_rejected():
    matrix = [[1, 0, 0], [0, 1, 0], [1, 0, -10]]
    with pytest.raises(EdgeDataError, match='pole'):
        transform_points([[10, 2]], matrix)
    with pytest.raises(EdgeDataError, match='pole'):
        transform_points([[5, 2], [15, 2]], matrix)
    expected = [[4., 8.], [12., 16.]]
    assert np.allclose(transform_points([[1, 2], [3, 4]], np.diag([4, 4, 1]) * 1e-10), expected)


def test_calibration_cannot_leak_between_photographs(bundle):
    atlas = EdgeAtlas(bundle)
    result = atlas.projected_mm('edge')
    assert result['points'][1] == [42.5, 25.]
    assert result['units'] == 'projected_mm'
    assert result['surface_distance'] is False
    assert result['calibration']['uncertainty_mm'] is None
    with pytest.raises(EdgeDataError, match='source-specific'):
        atlas.projected_mm('other')
    with pytest.raises(EdgeDataError, match='another source'):
        atlas.projected_mm('other', 'ruler-a')


def test_ambiguous_calibration_requires_explicit_choice(bundle):
    second = deepcopy(bundle['calibrations'][0])
    second['id'] = 'ruler-a-lower'
    bundle['calibrations'].append(second)
    atlas = EdgeAtlas(bundle)
    with pytest.raises(EdgeDataError, match='one source-specific'):
        atlas.projected_mm('edge')
    assert atlas.projected_mm('edge', 'ruler-a-lower')['calibration']['id'] == 'ruler-a-lower'


def test_registration_preserves_direction_and_requires_new_review(bundle):
    atlas = EdgeAtlas(bundle)
    moved = atlas.map_to_source('edge', 'half-size')
    assert moved['points'] == [[45., 2.], [47.5, 27.], [45., 52.]]
    assert moved['source_id'] == 'scan-b'
    assert moved['status'] == 'provisional' and moved['uncertainty_px'] is None
    assert moved['visibility'] == 'unreviewed_after_transfer'
    with pytest.raises(EdgeDataError, match='another source'):
        atlas.map_to_source('other', 'half-size')
    bundle['registrations'][0]['matrix'][0][2] = 100
    with pytest.raises(EdgeDataError, match='outside source'):
        EdgeAtlas(bundle).map_to_source('edge', 'half-size')


def compare(a, b, **kw):
    return compare_profiles(a, b, bounds_a=[0, 0, 100, 100], bounds_b=[0, 0, 100, 100], **kw)


def test_matching_cut_shape_ignores_only_translation_and_tilt():
    a = [observation()]
    b = [observation('b', 'scan-b', 'f40r', [[60, 0], [70, 50], [70, 100]])]
    score = compare(a, b)
    assert score['rms'] < 1e-12 and score['correlation'] == pytest.approx(1)
    assert score['common_coverage'] == 1
    assert score['historical_contact_established'] is False
    changed = [observation('c', 'scan-b', 'f41r', [[60, 0], [62, 50], [70, 100]])]
    assert compare(a, changed)['rms'] > .02


def test_hidden_gaps_are_never_bridged():
    pieces = [observation('top-piece', points=[[80, 0], [82, 25]]),
              observation('bottom-piece', points=[[82, 75], [80, 100]])]
    score = compare(pieces, [observation('b', 'scan-b')], min_coverage=.5)
    assert .50 < score['common_coverage'] < .52
    assert not any(.25 < t < .75 for t in score['normalized_positions'])
    with pytest.raises(EdgeDataError, match='coverage'):
        compare(pieces, [observation('b', 'scan-b')], min_coverage=.8)


def test_opposite_faces_require_explicit_mirror():
    a = [observation()]
    b = [observation('verso', 'scan-b', 'f39v', [[20, 0], [15, 50], [20, 100]])]
    with pytest.raises(EdgeDataError, match='mirror_b'):
        compare(a, b)
    assert compare(a, b, mirror_b=True)['rms'] < 1e-12


@pytest.mark.parametrize('mutation,match', [
    (lambda a: a[0].update(kind='occluded_edge'), 'visible edges'),
    (lambda a: a[0].update(status='provisional'), 'provisional'),
    (lambda a: a.append(observation('b', source='scan-b')), 'source_id'),
    (lambda a: a.append(observation('b', folio='f40r')), 'folio'),
    (lambda a: a.append(observation('b', points=[[81, 10], [82, 20]])), 'overlapping'),
    (lambda a: a[0].update(points=[[80, 0], [85, 80], [80, 30]]), 'monotone'),
])
def test_comparison_rejects_incompatible_evidence(mutation, match):
    a = [observation()]
    mutation(a)
    with pytest.raises(EdgeDataError, match=match):
        compare(a, [observation('b', 'scan-b')])


def test_comparison_has_explicit_provisional_mode():
    a = [observation(status='provisional')]
    score = compare(a, [observation('b', 'scan-b')], allow_provisional=True)
    assert score['provisional_included'] is True


def test_top_edge_mirroring_reverses_horizontal_position():
    a = [observation(points=[[0, 10], [25, 20], [100, 10]], edge='top')]
    b = [observation('b', 'scan-b', 'f39v', [[0, 10], [75, 20], [100, 10]], edge='top')]
    assert compare(a, b, mirror_b=True)['rms'] < 1e-12


def sequential(bundle):
    bundle['sequences'] = dict(recto=dict(direction='back cover toward front',
                                         anchor_source_ids=['scan-a'], source_ids=['scan-a', 'scan-b']))
    bundle['transitions'] = [dict(id='step-1', sequence_id='recto', step=1,
                                  from_source_id='scan-a', to_source_id='scan-b',
                                  status='reviewed', registration_id='half-size',
                                  observation_ids=['other'], reason='Established layer retained; new edge traced.')]
    bundle['observations'][-1]['provenance'].update(sequence_id='recto', transition_id='step-1',
                                                  predecessor_observation_id='edge')
    return bundle


def test_cover_sequence_and_predecessor_references_validate(bundle):
    validate(sequential(bundle))


@pytest.mark.parametrize('mutation,match', [
    (lambda b: b['sequences']['recto'].update(anchor_source_ids=['missing-cover']), 'known source'),
    (lambda b: b['transitions'][0].update(sequence_id='wrong'), 'unknown sequence'),
    (lambda b: b['transitions'][0].update(step=-1), 'nonnegative integer'),
    (lambda b: b['transitions'][0].update(registration_id='wrong'), 'transition direction'),
    (lambda b: b['transitions'][0].update(observation_ids=['wrong']), 'known observation'),
    (lambda b: b['observations'][-1]['provenance'].update(predecessor_observation_id='other'), 'predecessor'),
    (lambda b: b['observations'][-1]['provenance'].update(transition_id='wrong'), 'unknown reference'),
])
def test_sequence_reference_failures_do_not_pass_silently(bundle, mutation, match):
    sequential(bundle)
    mutation(bundle)
    with pytest.raises(EdgeDataError, match=match):
        validate(bundle)


def carry_bundle(bundle):
    bundle['sources']['scan-c'] = dict(id='scan-c', frame='image', warp='recorded', width=100, height=100)
    bundle['observations'][0].update(kind='stack_edge', folio=None)
    bundle['sequences'] = dict(recto=dict(direction='back cover toward front',
                                         anchor_source_ids=['scan-a'], source_ids=['scan-b', 'scan-c']))
    bundle['registrations'].append(dict(id='translate', from_source_id='scan-b', to_source_id='scan-c',
                                        status='provisional', matrix=[[1, 0, 3], [0, 1, 4], [0, 0, 1]]))
    bundle['transitions'] = [dict(id='step-0', sequence_id='recto', step=0,
                                  from_source_id='scan-a', to_source_id='scan-b', status='reviewed',
                                  registration_id='half-size', observation_ids=[]),
                             dict(id='step-1', sequence_id='recto', step=1,
                                  from_source_id='scan-b', to_source_id='scan-c', status='provisional',
                                  registration_id='translate', observation_ids=[])]
    return bundle


def test_carry_forward_composes_every_step_without_inventing_identity(bundle):
    atlas = EdgeAtlas(carry_bundle(bundle))
    result = atlas.carry_forward('edge', 'recto', 'scan-c')
    assert result['points'] == [[48., 6.], [50.5, 31.], [48., 56.]]
    assert result['folio'] is None and result['kind'] == 'stack_edge'
    assert result['status'] == 'provisional' and result['visibility'] == 'unknown'
    assert result['identity_chain_verified'] is False
    assert result['uncertainty_px'] is None
    assert result['provenance']['transition_ids'] == ['step-0', 'step-1']
    assert result['provenance']['registration_ids'] == ['half-size', 'translate']
    composed = result['provenance']['composed_matrix']
    assert np.allclose(transform_points(bundle['observations'][0]['points'], composed), result['points'])
    assert atlas.bundle['observations'][0]['status'] == 'reviewed'


@pytest.mark.parametrize('mutation,match', [
    (lambda b: b['transitions'].pop(0), 'missing or ambiguous'),
    (lambda b: b['transitions'][0].update(status='unresolved'), 'unresolved transition'),
    (lambda b: b['transitions'][0].update(registration_id=None), 'missing or wrong-direction'),
    (lambda b: b['transitions'][0].update(step=4), 'missing or ambiguous'),
    (lambda b: b['observations'][0].update(status='provisional'), 'reviewed'),
    (lambda b: b['sequences']['recto']['source_ids'].insert(0, 'scan-a'), 'repeated source'),
])
def test_carry_forward_refuses_gaps_and_unreviewed_seeds(bundle, mutation, match):
    carry_bundle(bundle)
    mutation(bundle)
    with pytest.raises(EdgeDataError, match=match):
        EdgeAtlas(bundle).carry_forward('edge', 'recto', 'scan-c')


def test_carry_forward_refuses_reverse_and_wrong_sequence(bundle):
    atlas = EdgeAtlas(carry_bundle(bundle))
    with pytest.raises(EdgeDataError, match='later'):
        atlas.carry_forward('other', 'recto', 'scan-a')
    with pytest.raises(EdgeDataError, match='unknown sequence'):
        atlas.carry_forward('edge', 'verso', 'scan-c')
    with pytest.raises(EdgeDataError, match='both belong'):
        atlas.carry_forward('edge', 'recto', 'unlisted')


def test_carry_forward_refuses_clipped_intermediate_geometry(bundle):
    carry_bundle(bundle)
    bundle['registrations'][0]['matrix'][0][2] = 100
    with pytest.raises(EdgeDataError, match='outside source'):
        EdgeAtlas(bundle).carry_forward('edge', 'recto', 'scan-c')


def test_shipped_atlas_retains_sequence_order_and_reference_status():
    from vmsspatial import paths
    path = paths.resolve('manuscript/page_edges.json.gz', required=False)
    if path is None:
        pytest.skip('page-edge product has not been built')
    atlas = load(path)
    b = atlas.bundle
    for seqid, sequence in b['sequences'].items():
        ordered = sequence['anchor_source_ids'] + sequence['source_ids']
        assert len(ordered) == len(set(ordered))
        for t in b.get('transitions', []):
            if t['sequence_id'] == seqid:
                assert ordered[t['step']:t['step'] + 2] == [t['from_source_id'], t['to_source_id']]
    for obs in b['observations']:
        if obs['provenance']['method'] == 'legacy_independent_outline_reference_only':
            assert obs['status'] == 'provisional'
    for calibration in b['calibrations']:
        source_observations = [o for o in b['observations'] if o['source_id'] == calibration['source_id']]
        assert source_observations
        measured = atlas.projected_mm(source_observations[0]['id'], calibration['id'])
        assert measured['surface_distance'] is False


def test_shipped_msi_polylines_preserve_sampled_points_and_gaps():
    from vmsspatial import paths
    path = paths.resolve('manuscript/page_edges.json.gz', required=False)
    audit_path = paths.resolve('manuscript/msi_leaf_audit.json.gz', required=False)
    if path is None or audit_path is None:
        pytest.skip('edge atlas or frozen MSI audit is absent')
    atlas = load(path)
    with gzip.open(audit_path, 'rt', encoding='utf-8') as f:
        audit = json.load(f)
    for folio, page in audit['pages'].items():
        for edge, measured in page['measured_edges'].items():
            segments = atlas.edges(folio, source_id=f'msi:{folio}:450:upright', edge=edge)
            points = np.asarray(measured, dtype=float)[:, :2]
            axis = int(edge in ('fold', 'outer'))
            if axis:
                points = points[:, ::-1]
            points = points[np.argsort(points[:, axis])]
            # A union of observed samples must remain a union; clamp gaps must
            # not turn into inferred continuity in the shipped integration.
            actual = np.concatenate([s['points'] for s in segments])
            actual = actual[np.argsort(actual[:, axis])]
            assert np.allclose(actual, points)
            for s in segments:
                assert np.max(np.diff(np.asarray(s['points'])[:, axis])) <= (375 if axis else 225)


def contour_review(bundle):
    row = bundle['observations'][0]
    row.update(review_contract='visible_contour_v2', visibility='visible',
               boundary_role='visible_cut_contour',
               ownership_evidence=dict(predecessor_source_id='scan-b',
                                       basis='Exposed predecessor texture remains outside each checked cut segment.',
                                       outside_surface='identified_predecessor',
                                       span_checks=[dict(segment_index=0, inside_point=[78.5, 25], outside_point=[86.5, 25]),
                                                    dict(segment_index=1, inside_point=[78.5, 75], outside_point=[86.5, 75])]))
    return bundle


def test_explicit_contour_contract_accepts_span_by_span_evidence(bundle):
    validate(contour_review(bundle))


@pytest.mark.parametrize('mutation,match', [
    (lambda r: r.update(visibility='hidden'), 'explicitly visible'),
    (lambda r: r.update(boundary_role='physical_cut'), 'visible_cut_contour'),
    (lambda r: r.pop('ownership_evidence'), 'ownership evidence'),
    (lambda r: r['ownership_evidence'].update(predecessor_source_id='missing'), 'another known source'),
    (lambda r: r['ownership_evidence'].update(basis='  '), 'explain'),
    (lambda r: r['ownership_evidence']['span_checks'].pop(), 'every interpolated span'),
    (lambda r: r['ownership_evidence']['span_checks'][1].update(segment_index=0), 'exactly once'),
    (lambda r: r['ownership_evidence']['span_checks'][0].update(inside_point=[110, 25]), 'outside source'),
    (lambda r: r['ownership_evidence']['span_checks'][0].update(inside_point=[90, 25]), 'straddle'),
    (lambda r: r['ownership_evidence']['span_checks'][0].update(inside_point=[80, 70]), 'project onto'),
])
def test_contour_contract_refuses_unchecked_or_wrong_frame_spans(bundle, mutation, match):
    contour_review(bundle)
    mutation(bundle['observations'][0])
    with pytest.raises(EdgeDataError, match=match):
        validate(bundle)


def test_gutter_contract_cannot_claim_hidden_cut_or_predecessor_ownership(bundle):
    contour_review(bundle)
    row = bundle['observations'][0]
    row.update(edge='fold', boundary_role='visible_binding_entry', concealed_extent_known=False)
    with pytest.raises(EdgeDataError, match='gutter exterior'):
        validate(bundle)
    row['ownership_evidence']['outside_surface'] = 'facing_leaf'
    validate(bundle)
    row['concealed_extent_known'] = True
    with pytest.raises(EdgeDataError, match='concealed physical extent'):
        validate(bundle)


def test_incomplete_contour_review_can_only_be_provisional(bundle):
    row = bundle['observations'][0]
    row.update(review_contract='visible_contour_v2', status='provisional')
    validate(bundle)
    row['status'] = 'reviewed'
    with pytest.raises(EdgeDataError, match='explicitly visible'):
        validate(bundle)


def test_transfers_do_not_mislabel_old_span_evidence_as_destination_coordinates(bundle):
    atlas = EdgeAtlas(contour_review(carry_bundle(bundle)))
    for moved in (atlas.map_to_source('edge', 'half-size'), atlas.carry_forward('edge', 'recto', 'scan-c')):
        assert moved['status'] == 'provisional'
        assert 'ownership_evidence' not in moved and 'review_contract' not in moved
        assert moved['provenance']['source_review']['review_contract'] == 'visible_contour_v2'
        assert moved['provenance']['source_review']['ownership_evidence']['span_checks'][0]['inside_point'] == [78.5, 25]


def patch_witness(bundle):
    contour_review(bundle)
    for source in bundle['sources'].values():
        source['sha256'] = ('a' if source['id'] == 'scan-a' else 'b') * 64
    bundle['observations'][0]['ownership_evidence']['matched_exposed_patch'] = dict(
        previous_source_id='scan-b', current_source_id='scan-a',
        previous_source_sha256='b' * 64, current_source_sha256='a' * 64,
        previous_box=[20, 20, 28, 80], current_box=[90, 20, 98, 80], ncc=.92,
        corrected_clearance_px=999999)
    return bundle


def test_matched_exposed_patch_validates_source_identity_and_actual_clearance(bundle):
    validate(patch_witness(bundle))
    # A plausible but wrong contour and internally consistent span checks must
    # still fail when they enclose the independently matched older-leaf patch.
    row = bundle['observations'][0]
    row['points'] = (np.asarray(row['points']) + [10, 0]).tolist()
    for check in row['ownership_evidence']['span_checks']:
        check['inside_point'][0] += 10
        check['outside_point'][0] += 10
    with pytest.raises(EdgeDataError, match='entire patch must be outside'):
        validate(bundle)


@pytest.mark.parametrize('mutation,match', [
    (lambda w: w.update(current_source_id='scan-b'), 'source identity mismatch'),
    (lambda w: w.update(previous_source_id='scan-a'), 'source identity mismatch'),
    (lambda w: w.update(current_source_sha256='c' * 64), 'source hash'),
    (lambda w: w.update(previous_box=[-1, 20, 28, 80]), 'outside source'),
    (lambda w: w.update(current_box=[90, 20, 101, 80]), 'outside source'),
    (lambda w: w.update(ncc=.84), 'NCC'),
    (lambda w: w.update(ncc=float('nan')), 'NCC'),
    (lambda w: w.update(ncc=1.01), 'NCC'),
])
def test_matched_patch_rejects_bad_provenance_or_measurement(bundle, mutation, match):
    patch_witness(bundle)
    mutation(bundle['observations'][0]['ownership_evidence']['matched_exposed_patch'])
    with pytest.raises(EdgeDataError, match=match):
        validate(bundle)


def test_entire_patch_clearance_checks_vertices_and_never_extrapolates():
    from vmsspatial.page_edges import _outer_patch_clearance
    contour = [[80, 0], [80, 49], [96, 50], [80, 51], [80, 100]]
    assert _outer_patch_clearance(contour, [90, 20, 95, 80], 'r') == -6
    mirrored = [[100 - x, y] for x, y in contour]
    assert _outer_patch_clearance(mirrored, [5, 20, 10, 80], 'v') == -6
    with pytest.raises(EdgeDataError, match='whole matched exposed patch height'):
        _outer_patch_clearance([[80, 30], [80, 70]], [90, 20, 95, 80], 'r')
    with pytest.raises(EdgeDataError, match='monotone'):
        _outer_patch_clearance([[80, 0], [80, 80], [80, 30]], [90, 20, 95, 70], 'r')


def test_shipped_f114r_patch_rejects_reintroduced_straight_contour():
    from vmsspatial import paths
    path = paths.resolve('manuscript/page_edges.json.gz', required=False)
    if path is None:
        pytest.skip('edge atlas has not been built')
    atlas = load(path)
    bundle = atlas.bundle
    matches = [o for o in bundle['observations'] if o.get('folio') == 'f114r' and
               o.get('ownership_evidence', {}).get('matched_exposed_patch')]
    if not matches:
        pytest.skip('corrected f114r ownership witness is absent from this product version')
    row = matches[0]
    row['points'] = [[2400, y] for _, y in row['points']]
    for check in row['ownership_evidence']['span_checks']:
        i = check['segment_index']
        ym = (row['points'][i][1] + row['points'][i + 1][1]) / 2
        check.update(inside_point=[2380, ym], outside_point=[2420, ym])
    with pytest.raises(EdgeDataError, match='entire patch must be outside'):
        validate(bundle)


def whole_outline(bundle):
    """Two source identities, a cover-anchored step, and one complete footprint."""
    for sid,s in bundle['sources'].items():
        s['sha256']=('a' if sid=='scan-a' else 'b')*64
    bundle['sources']['scan-c']=dict(id='scan-c',frame='image',warp='recorded',width=100,height=100,sha256='c'*64)
    bundle['sequences']={'recto':dict(direction='from back cover',anchor_source_ids=['scan-a'],source_ids=['scan-b','scan-c'])}
    edges={k:dict(points_native=p,status='reviewed',reason='Visible contour inspected.',uncertain_spans=[])
           for k,p in {'top':[[10,10],[90,10]],'outer':[[90,10],[90,90]],
                       'bottom':[[10,90],[90,90]],'fold':[[10,10],[10,90]]}.items()}
    row=dict(id='whole-b',source_id='scan-b',predecessor_source_id='scan-a',folio='f40r',
             native_size=[100,100],status='provisional',source_sha256='b'*64,previous_source_sha256='a'*64,
             points_native=[[10,10],[90,10],[90,90],[10,90],[10,10]],edges=edges,
             coverage=dict(modeled_perimeter_fraction=1,visible_reviewed_fraction=None))
    bundle['outline_models']=[row]
    return bundle


def test_whole_outline_queries_preserve_modeled_spans_and_copy_isolation(bundle):
    whole_outline(bundle)
    bundle['outline_models'][0]['edges']['outer']['uncertain_spans']=[
        dict(start=0,end=1,reason='Modeled continuation under holding strip.')]
    atlas=EdgeAtlas(bundle)
    found=atlas.outlines('f40r',source_id='scan-b')
    assert len(found)==1 and found[0]['coverage']['modeled_perimeter_fraction']==1
    assert found[0]['edges']['outer']['uncertain_spans'][0]['start']==0
    assert atlas.outlines('f40r',reviewed_only=True)==[]
    # Full modeled closures never become evidence segments implicitly.
    assert atlas.edges('f40r',reviewed_only=False,kind=None)==[]
    found[0]['points_native'][0][0]=99
    found[0]['edges']['outer']['uncertain_spans'].clear()
    again=atlas.outlines('f40r')[0]
    assert again['points_native'][0][0]==10 and again['edges']['outer']['uncertain_spans']
    with pytest.raises(EdgeDataError,match='unknown source'):
        atlas.outlines('f40r',source_id='unknown')


@pytest.mark.parametrize('mutation,match',[
    (lambda r:r['points_native'][-1].__setitem__(0,11),'explicitly closed'),
    (lambda r:r.update(source_id='unknown'),'known sources'),
    (lambda r:r.update(predecessor_source_id='scan-c'),'immediate prior'),
    (lambda r:r.update(sequence_id='unknown'),'immediate prior'),
    (lambda r:r.update(frame='normalized'),'frame=image'),
    (lambda r:r.update(native_size=[200,200]),'source raster'),
    (lambda r:r['points_native'][1].__setitem__(0,101),'outside source'),
    (lambda r:r['edges'].pop('fold'),'exactly four sides'),
    (lambda r:r['edges']['top']['points_native'][1].__setitem__(0,89),'corner endpoints'),
    (lambda r:r['edges']['outer']['points_native'].insert(1,[80,50]),'four side paths'),
    (lambda r:r.update(source_sha256='0'*64),'current source hash'),
    (lambda r:r.update(previous_source_sha256='0'*64),'predecessor source hash'),
    (lambda r:r['edges']['outer'].update(uncertain_spans=[dict(start=0,end=2,reason='strip')]),'span indexes'),
    (lambda r:r['edges']['outer'].update(uncertain_spans=[dict(start=0,end=1,reason='')]),'needs a reason'),
    (lambda r:r.update(status='exact'),'model status'),
    (lambda r:r['edges']['fold'].update(concealed_extent_known=True),'concealed cut'),
    (lambda r:r.update(evidence={'review_withdrawn':True}),'rejected outline'),
])
def test_whole_outline_requires_complete_named_frame_and_sequence(bundle,mutation,match):
    whole_outline(bundle)
    mutation(bundle['outline_models'][0])
    with pytest.raises(EdgeDataError,match=match):
        validate(bundle)


def test_reviewed_whole_model_can_retain_uncertainty_without_claiming_full_visibility(bundle):
    whole_outline(bundle)
    row=bundle['outline_models'][0]
    row['status']='reviewed'
    row['edges']['outer']['uncertain_spans']=[dict(start=0,end=1,reason='Under holding strip.')]
    assert len(EdgeAtlas(bundle).outlines('f40r',reviewed_only=True))==1
    row['coverage']['visible_reviewed_fraction']=1
    with pytest.raises(EdgeDataError,match='fully visible reviewed'):
        validate(bundle)


def native_contact_span(bundle):
    whole_outline(bundle)
    row=bundle['outline_models'][0];edge=row['edges']['outer']
    edge['boundary_role']='visible_cut_contour'
    obs=observation('native-cut','scan-b','f40r',points=deepcopy(edge['points_native']),
        review_contract='visible_contour_v2',visibility='visible',boundary_role='visible_cut_contour',
        ownership_evidence=dict(predecessor_source_id='scan-a',basis='Native comparison identifies current parchment inside and predecessor parchment outside.',
            outside_surface='identified_predecessor',span_checks=[dict(segment_index=0,inside_point=[85,50],outside_point=[95,50])]))
    bundle['observations'].append(obs)
    review=dict(id='native-review',edge='outer',start=0,end=1,status='verified',
        basis='native_cross_surface_cut_verification',source_sha256='b'*64,
        span_geometry_sha256=outline_span_sha256(edge['points_native']),observation_id=obs['id'],
        reason='Current free cut and two different surfaces inspected at native resolution.',
        evidence_refs=[dict(source_id=sid,source_sha256=bundle['sources'][sid]['sha256'],inspection_scale='native',reference=sid+'#native-boundary-crop')
                       for sid in ('scan-a','scan-b')])
    row['contact_edge_reviews']=[review]
    return row,obs,review


def test_complete_reviewed_outline_is_not_contact_analysis_proof(bundle):
    whole_outline(bundle);bundle['outline_models'][0]['status']='reviewed'
    atlas=EdgeAtlas(bundle);draft=atlas.outlines('f40r')
    gate=atlas.outline_analysis_eligibility('f40r')[0]
    assert not gate['whole_outline_eligible'] and gate['eligible_spans']==[]
    assert gate['source_sha256']=='b'*64 and gate['historical_contact_established'] is False
    assert 'No explicit native' in gate['reasons'][0]
    assert atlas.outlines('f40r')==draft


def test_native_span_qualifies_without_promoting_whole_outline_or_history(bundle):
    row,obs,review=native_contact_span(bundle);atlas=EdgeAtlas(bundle)
    gate=atlas.outline_analysis_eligibility('f40r',source_id='scan-b')[0]
    assert not gate['whole_outline_eligible'] and len(gate['eligible_spans'])==1
    span=gate['eligible_spans'][0]
    assert span['points_native']==obs['points'] and span['observation_id']=='native-cut'
    assert span['evidence_refs']==review['evidence_refs'] and span['historical_contact_established'] is False
    span['points_native'][0][0]=0
    assert atlas.outline_analysis_eligibility('f40r')[0]['eligible_spans'][0]['points_native'][0][0]==90


@pytest.mark.parametrize('mutation,reason',[
    (lambda r,o,v:v.update(source_sha256='0'*64),'source hash'),
    (lambda r,o,v:v.update(span_geometry_sha256='0'*64),'geometry has changed'),
    (lambda r,o,v:v.update(status='reviewed'),'No explicit native'),
    (lambda r,o,v:o.pop('review_contract'),'does not verify'),
    (lambda r,o,v:v['evidence_refs'].pop(0),'Both current'),
    (lambda r,o,v:v['evidence_refs'][0].update(inspection_scale='preview'),'native evidence reference'),
    (lambda r,o,v:r['edges']['outer'].update(boundary_role='image_crop'),'not a verified free cut'),
    (lambda r,o,v:r['edges']['outer'].update(boundary_role='visible_binding_entry'),'not a verified free cut'),
    (lambda r,o,v:r['edges']['outer'].update(uncertain_spans=[dict(start=0,end=1,reason='Holder conceals cut')]),'explicitly uncertain'),
    (lambda r,o,v:r['edges']['outer'].update(uncertainty_bands_native=[dict(points=[[88,40],[92,40],[92,60],[88,60],[88,40]],reason='Holder')]),'uncertainty band'),
    (lambda r,o,v:o['ownership_evidence'].update(outside_surface='unidentified_underleaf'),'not independently identified'),
])
def test_contact_gate_rejects_insufficient_or_stale_proof_without_hiding_draft(bundle,mutation,reason):
    row,obs,review=native_contact_span(bundle);mutation(row,obs,review)
    atlas=EdgeAtlas(bundle)
    assert atlas.outlines('f40r')
    gate=atlas.outline_analysis_eligibility('f40r')[0]
    assert not gate['eligible_spans'] and any(reason in r for r in gate['reasons'])


def test_contact_review_is_bound_to_geometry_and_local_uncertainty(bundle):
    row,obs,review=native_contact_span(bundle)
    row['edges']['outer']['uncertainty_bands_native']=[dict(points=[[88,0],[92,0],[92,5],[88,5],[88,0]],reason='Band outside reviewed span')]
    assert EdgeAtlas(bundle).outline_analysis_eligibility('f40r')[0]['eligible_spans']
    # Change the complete display ring consistently, leaving the prior review stale.
    for path in [row['points_native']]+[e['points_native'] for e in row['edges'].values()]:
        for point in path:
            if point[0]==90:point[0]=89
    atlas=EdgeAtlas(bundle);assert atlas.outlines('f40r')
    gate=atlas.outline_analysis_eligibility('f40r')[0]
    assert not gate['eligible_spans'] and any('geometry has changed' in r for r in gate['reasons'])


def test_contact_proof_qualifies_only_free_cut_part_of_mixed_side(bundle):
    row,obs,review=native_contact_span(bundle)
    edge=row['edges']['outer'];edge['points_native'].insert(1,[90,50]);row['points_native'].insert(2,[90,50])
    edge.update(boundary_role='mixed_surface_boundary',role_spans=[
        dict(start=0,end=1,boundary_role='image_crop',reason='Crop limit'),
        dict(start=1,end=2,boundary_role='visible_cut_contour',reason='Actual free cut')])
    obs['points']=deepcopy(edge['points_native'][1:])
    obs['ownership_evidence']['span_checks']=[dict(segment_index=0,inside_point=[85,70],outside_point=[95,70])]
    review.update(start=1,end=2,span_geometry_sha256=outline_span_sha256(obs['points']))
    gate=EdgeAtlas(bundle).outline_analysis_eligibility('f40r')[0]
    assert len(gate['eligible_spans'])==1 and gate['eligible_spans'][0]['start']==1
    assert not gate['whole_outline_eligible']


def test_outline_accepts_nested_source_evidence_and_reversed_ring_direction(bundle):
    whole_outline(bundle)
    row=bundle['outline_models'][0]
    row['evidence']=dict(source_sha256=row.pop('source_sha256'),predecessor_sha256=row.pop('previous_source_sha256'))
    row['points_native']=row['points_native'][::-1]
    validate(bundle)


def test_six_complete_sequence_models_validate_against_actual_sources():
    from pathlib import Path
    study=Path(__file__).resolve().parents[3]/'research/bifolium_drift_20261030/msi_parchment/page_edges'
    product=study/'full_outlines.json'
    if not product.exists():
        pytest.skip('study full-outline evidence is not installed with standalone toolkit')
    bundle=json.loads((study/'atlas.json').read_text(encoding='utf-8'))
    rows=json.loads(product.read_text(encoding='utf-8'))['observations']
    bundle['outline_models']=rows
    atlas=EdgeAtlas(bundle)
    assert {'f1v','f2v','f3v','f116r','f115r','f114r'} <= {r['folio'] for r in rows}
    assert len({r['source_id'] for r in rows})==len(rows)
    by_folio={r['folio']:r for r in rows}
    originals=json.loads((study/'full_outline_work/front/outlines.json').read_text(encoding='utf-8'))['observations']
    originals=[r for r in originals if r['folio']!='f3v']
    originals.append(json.loads((study/'full_outline_work/f3v_holder/outline.json').read_text(encoding='utf-8')))
    originals.extend(json.loads((study/'full_outline_work/back'/f'{f}.json').read_text(encoding='utf-8'))
                     for f in ('f116r','f115r','f114r'))
    for original in originals:
        current=by_folio[original['folio']]
        if current['points_native']!=original['points_native'] and original['folio'] in {'f1v','f2v','f114r'}:
            geometry=pytest.importorskip('shapely.geometry')
            repair=current['evidence']['junction_repair']
            assert len(repair['corner_native'])==2 and repair['reason']
            assert repair['maximum_trimmed_arclength_native']<=20
            assert geometry.Polygon(current['points_native']).is_valid
            assert geometry.LineString(current['points_native']).hausdorff_distance(
                geometry.LineString(original['points_native']))<=6
        else:
            assert current['points_native']==original['points_native']
    for row in rows:
        assert atlas.outlines(row['folio'],source_id=row['source_id'])
        assert all(len(surface['points_native'])>=5 for surface in row.get('components',[row]))


def test_holder_uncertainty_band_preserves_unknown_extent(bundle):
    whole_outline(bundle)
    row=bundle['outline_models'][0]
    band=dict(points=[[85,10],[95,10],[95,90],[85,90],[85,10]],reason='Holder obscures exact cut.')
    row['edges']['outer']['uncertainty_band_native']=band
    validate(bundle)
    row['coverage']['visible_reviewed_fraction']=1
    with pytest.raises(EdgeDataError,match='fully visible reviewed'):validate(bundle)
    row['coverage']['visible_reviewed_fraction']=None
    band['points'][-1]=[86,10]
    with pytest.raises(EdgeDataError,match='band must be closed'):validate(bundle)


def complex_outline(bundle):
    from copy import deepcopy
    whole_outline(bundle)
    row=bundle['outline_models'][0]
    component=dict(id='surface-b-1',folio='f40r',label='Identified right surface',
                   ownership_status='catalog_face_identified',closed=True,status='provisional',
                   physical_perimeter_complete=False,points_native=row.pop('points_native'),
                   edges=row.pop('edges'),coverage=row.pop('coverage'),
                   internal_fold_lines=[dict(points_native=[[50,10],[50,90]],role='internal_fold_not_cut')])
    other=deepcopy(component)
    other.update(id='surface-b-2',folio=None,label='Left visible catalog-group surface',
                 ownership_status='connected_visible_surface_catalog_group_only')
    other['edges']['top']['boundary_role']='image_crop'
    # A second visible surface has its own geometry; the source has no joined ring.
    for surface,dx in [(component,0),(other,-5)]:
        for p in surface['points_native']:p[0]+=dx
        for edge in surface['edges'].values():
            for p in edge['points_native']:p[0]+=dx
    row.update(folio='catalog spread',catalog_label='catalog spread',components=[component,other],
               predecessors_by_sequence={'recto':row.pop('predecessor_source_id')},
               predecessor_sha256_by_sequence={'recto':row.pop('previous_source_sha256')})
    return row


def test_component_queries_preserve_source_container_and_unknown_ownership(bundle):
    complex_outline(bundle)
    atlas=EdgeAtlas(bundle)
    found=atlas.outlines('f40r')
    assert found==atlas.outlines('catalog spread') and len(found)==1
    assert 'points_native' not in found[0] and len(found[0]['components'])==2
    assert found[0]['components'][1]['folio'] is None
    assert atlas.outlines('Left visible catalog-group surface')==[]
    found[0]['components'][0]['points_native'][0][0]=99
    assert atlas.outlines('f40r')[0]['components'][0]['points_native'][0][0]==10
    assert atlas.edges('f40r',reviewed_only=False,kind=None)==[]


def test_contact_gate_scopes_known_component_without_inventing_other_owner(bundle):
    complex_outline(bundle);atlas=EdgeAtlas(bundle)
    assert len(atlas.outline_analysis_eligibility('f40r'))==1
    all_surfaces=atlas.outline_analysis_eligibility('catalog spread')
    assert len(all_surfaces)==2
    unknown=atlas.outline_analysis_eligibility('catalog spread',component_id='surface-b-2')[0]
    assert unknown['folio'] is None and not unknown['eligible_spans']
    assert any('identity is unresolved' in reason for reason in unknown['reasons'])


@pytest.mark.parametrize('mutation,match',[
    (lambda r:r.update(points_native=[]),'source-level ring'),
    (lambda r:r['components'][1].update(folio='f41v'),'ownership must keep folio null'),
    (lambda r:r['components'][1].update(id='surface-b-1'),'duplicate id'),
    (lambda r:r['components'][1].update(physical_perimeter_complete=True),'complete physical cut'),
    (lambda r:r['components'][0]['internal_fold_lines'][0].update(role='visible_cut_contour'),'distinguished from a cut'),
    (lambda r:r['predecessor_sha256_by_sequence'].update(recto='x'*64),'predecessor source hash'),
    (lambda r:r['predecessors_by_sequence'].update(recto='scan-c'),'immediate prior'),
])
def test_components_reject_false_geometry_ownership_and_lineage(bundle,mutation,match):
    row=complex_outline(bundle)
    mutation(row)
    with pytest.raises(EdgeDataError,match=match):validate(bundle)


def test_mixed_boundary_roles_and_plural_uncertainty_are_preserved(bundle):
    row=complex_outline(bundle)
    edge=row['components'][0]['edges']['fold']
    edge.update(boundary_role='mixed_surface_boundary',role_spans=[
        dict(start=0,end=1,boundary_role='visible_binding_entry',reason='Visible attachment; concealed cut unknown.')])
    band=dict(points=[[8,10],[12,10],[12,90],[8,90],[8,10]],reason='Holder obscures extent.')
    edge['uncertainty_bands_native']=[band,dict(points=[[14,10],[18,10],[18,90],[14,90],[14,10]],reason='Second holder.')]
    edge['uncertainty_band_native']=band
    atlas=EdgeAtlas(bundle)
    assert len(atlas.outlines('f40r')[0]['components'][0]['edges']['fold']['uncertainty_bands_native'])==2
    edge['role_spans'][0]['start']=1
    with pytest.raises(EdgeDataError,match='contiguous indexes'):validate(bundle)
    edge['role_spans'][0]['start']=0
    edge['uncertainty_bands_native'][1]['points'][-1]=[15,10]
    with pytest.raises(EdgeDataError,match='band must be closed'):validate(bundle)


def layer_bundle(bundle):
    for sid,s in bundle['sources'].items():
        s['sha256']=('a' if sid=='scan-a' else 'b')*64
        s['label']='39r' if sid=='scan-a' else '38r'
    bundle['sources']['scan-c']=dict(id='scan-c',frame='image',warp='recorded',width=100,height=100,sha256='c'*64,label='37r')
    bundle['sequences']={'r':dict(direction='back cover toward front',anchor_source_ids=['scan-a'],source_ids=['scan-b','scan-c'])}
    row=dict(id='layer-a-in-b',source_id='scan-b',origin_source_id='scan-a',folio='f39r',frame='image',warp='recorded',
             source_sha256='b'*64,origin_source_sha256='a'*64,edge=None,kind='exposed_surface',points_native=[],
             status='provisional',identity_status='provisional',visibility='visible',visibility_status='provisional',
             origin_ownership_basis='inspected_outline',
             reason='Distinct older-leaf ink patch matches locally.',
             lineage=dict(sequence_id='r',source_ids=['scan-a','scan-b'],registration_ids=['half-size'],transition_ids=[None],
                          registration_chain_complete=True,cover_chain_complete=False,local_identity_only=False),
             evidence=dict(method='automatic_local_texture',patches=[dict(origin_box=[70,20,90,40],current_box=[75,20,95,40],
                 ncc=.97,second_best_ncc=.70,reverse_error_px=.2,holder_excluded=True,
                 origin_foreground_fraction=1.,current_foreground_fraction=0.)]))
    bundle['layer_observations']=[row]
    return bundle


def test_layer_query_owns_folio_separately_from_later_photo_and_returns_copies(bundle):
    layer_bundle(bundle)
    atlas=EdgeAtlas(bundle)
    found=atlas.layers('f39r',source_id='scan-b')
    assert len(found)==1 and found[0]['origin_source_id']=='scan-a'
    assert atlas.layers('f38r',source_id='scan-b')==[]
    assert atlas.layers(verified_only=True)==[]
    found[0]['evidence']['patches'][0]['current_box'][0]=0
    assert atlas.layers()[0]['evidence']['patches'][0]['current_box'][0]==75


@pytest.mark.parametrize('mutation,match',[
    (lambda r:r.update(folio='f38r'),'owning folio'),
    (lambda r:r.update(source_id='scan-a'),'distinct known'),
    (lambda r:r.update(origin_source_sha256='wrong'),'source hash'),
    (lambda r:r.update(frame='normalized'),'frame=image'),
    (lambda r:r['evidence'].update(patches=[]),'local image patch'),
    (lambda r:r['evidence']['patches'][0].update(current_box=[90,20,110,40]),'outside source'),
    (lambda r:r['evidence']['patches'][0].update(ncc=.89),'NCC, distractor'),
    (lambda r:r['evidence']['patches'][0].update(second_best_ncc=.94),'NCC, distractor'),
    (lambda r:r['evidence']['patches'][0].update(reverse_error_px=3),'NCC, distractor'),
    (lambda r:r['evidence']['patches'][0].update(holder_excluded=False),'holder exclusion'),
    (lambda r:r['evidence']['patches'][0].update(current_foreground_fraction=.1),'foreground ownership'),
    (lambda r:r.update(identity_status='verified'),'remain provisional'),
    (lambda r:r.update(origin_ownership_basis='photographed_folio'),'inspected physical ownership'),
    (lambda r:r['lineage'].update(registration_ids=[] ,transition_ids=[]),'cannot skip'),
    (lambda r:r['lineage'].update(registration_chain_complete=False),'local identity only'),
    (lambda r:r['lineage'].update(cover_chain_complete=True),'cover identity chain'),
    (lambda r:r.update(points_native=[[80,20],[80,40]]),'cannot invent edge'),
])
def test_layers_require_current_image_support_and_honest_lineage(bundle,mutation,match):
    layer_bundle(bundle);mutation(bundle['layer_observations'][0])
    with pytest.raises(EdgeDataError,match=match):validate(bundle)


def test_lower_scoring_manual_witness_requires_explicit_review_override(bundle):
    layer_bundle(bundle);r=bundle['layer_observations'][0]
    r.update(status='reviewed',identity_status='verified',visibility_status='verified')
    r['evidence'].update(method='reviewed_patch_witness',visual_review_basis='The same numeral and adjacent text inspected in native photographs.')
    r['evidence']['patches'][0].update(ncc=.68,holder_excluded=False)
    with pytest.raises(EdgeDataError,match='override reason'):validate(bundle)
    r['evidence']['threshold_override_reason']='Moving transparent holder changes appearance; explicit native-image review establishes local identity.'
    assert len(EdgeAtlas(bundle).layers(verified_only=True))==1


def test_failed_match_is_unobserved_not_a_visible_or_occluded_projected_line(bundle):
    layer_bundle(bundle);r=bundle['layer_observations'][0]
    r.update(kind='tracking_state',visibility='unobserved',evidence={})
    atlas=EdgeAtlas(bundle)
    assert atlas.layers()==[] and len(atlas.layers(visible_only=False))==1
    r['visibility']='occluded'
    with pytest.raises(EdgeDataError,match='positive reviewed occlusion'):validate(bundle)
    r.update(status='reviewed',visibility_status='verified',evidence=dict(method='reviewed_occlusion',visual_review_basis='Foreground leaf visibly covers the tracked region.'))
    validate(bundle)


def study_tracker():
    import importlib.util
    from pathlib import Path
    import sys
    path=Path(__file__).resolve().parents[3]/'research/bifolium_drift_20261030/msi_parchment/page_edges/layer_tracking.py'
    if not path.exists():pytest.skip('study tracker is not included in standalone toolkit')
    sys.path.insert(0,str(path.parent))
    spec=importlib.util.spec_from_file_location('page_layer_tracker_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_local_layer_match_rejects_flat_and_repeated_textures():
    tracker=study_tracker();rng=np.random.default_rng(73)
    patch=rng.integers(0,256,(21,21),dtype=np.uint8)
    image=rng.integers(0,256,(120,120),dtype=np.uint8)
    image[30:51,30:51]=patch
    match,reason=tracker.local_match(patch,image,[38,42])
    assert reason is None and match['ncc']>.999 and np.array_equal(match['center'],[40,40])
    image[30:51,65:86]=patch
    match,reason=tracker.local_match(patch,image,[57,40],search=25)
    assert match is None and reason=='ambiguous_distractor'
    assert tracker.local_match(np.ones((21,21),np.uint8),image,[40,40])[1]=='insufficient_texture'


def test_capture_registration_break_resets_active_layer_lineage(bundle):
    module=study_tracker();layer_bundle(bundle)
    tracker=object.__new__(module.Tracker)
    tracker.atlas=bundle;tracker.atlas['sequences']['v']=dict(direction='front',anchor_source_ids=[],source_ids=[])
    tracker.sources=bundle['sources'];tracker.models={'scan-a':dict(folio='f39r')}
    tracker.trusted_origins={'scan-a'};tracker.trusted_outline_origins={'scan-a'};tracker.contradictions=[]
    tracker.pair_regs={('scan-a','scan-b'):bundle['registrations'][0]};tracker.transitions={}
    tracker.match_owner=lambda *args:([],{'no_local_match':1})
    rows,assessment=tracker.run()
    assert len(rows)==2 and all(r['visibility']=='unobserved' and not r['points_native'] for r in rows)
    last=rows[-1]
    assert last['lineage']['source_ids']==['scan-a','scan-b','scan-c']
    assert last['lineage']['registration_ids']==['half-size']
    assert last['lineage']['local_identity_only'] and not last['lineage']['registration_chain_complete']
    assert assessment[-1]['status']=='reset'


def test_provisional_foreground_does_not_suppress_matching_older_surface_counterevidence():
    from collections import Counter
    module=study_tracker();tracker=object.__new__(module.Tracker)
    rng=np.random.default_rng(902)
    gray=rng.integers(0,256,(100,100),dtype=np.uint8)
    current=dict(gray=gray,S=np.eye(3),inverse=np.eye(3),mask=np.ones((100,100),np.uint8),
                 uncertain=np.zeros((100,100),np.uint8),strip=np.zeros((100,100),bool),preview_sha256='example')
    tracker.models={'origin':dict(folio='f39r'),'current':{}}
    tracker.trusted_outline_origins=set()
    tracker.searched_current_sources=set();tracker.searched_owner_sources=set();tracker.owner_current_searches=0
    tracker.image=lambda sid:current
    tracker.holder_free=lambda *args:True
    tracker.seeds=lambda sid:[dict(center=np.array([40.,40.]),boundary=np.array([60.,40.]),edge='outer',origin_box=[30,30,51,51])]
    tracker.contradictions=[];tracker.diagnostics=Counter()
    found,reasons=tracker.match_owner('origin','current',np.eye(3))
    assert found==[] and reasons['older_texture_inside_current_model']==1
    assert len(tracker.contradictions)==1 and tracker.contradictions[0]['patch']['ncc']>.999
    # A locally reviewed owner box can be tracked without a complete origin
    # outline; contrary foreground evidence must still be retained.
    del tracker.models['origin'];tracker.sources={'origin':{'label':'39r'}}
    found,reasons=tracker.match_owner('origin','current',np.eye(3))
    assert found==[] and tracker.contradictions[-1]['folio']=='f39r'
    # With clear exposed support, an unreviewed broad-origin model supplies a
    # surface match, not a physical edge merely because a proposed ring exists.
    current['mask'][:]=0
    tracker.edge_support=lambda *args:pytest.fail('Unreviewed origin must not generate a physical-cut segment')
    found,_=tracker.match_owner('origin','current',np.eye(3))
    assert len(found)==1 and found[0]['points_native']==[] and found[0]['edge'] is None
    # The same actual image match is still searched when no current outline
    # exists; it cannot establish exposure versus translucent show-through.
    del tracker.models['current']
    found,_=tracker.match_owner('origin','current',np.eye(3))
    assert len(found)==1 and not found[0]['visibility_supported'] and found[0]['points_native']==[]
    assert found[0]['patch']['current_foreground_fraction'] is None
    assert found[0]['patch']['foreground_ownership_not_checked'] is True


def test_automatic_named_seeds_require_inspected_ownership_not_a_source_folio():
    module=study_tracker();tracker=object.__new__(module.Tracker)
    rng=np.random.default_rng(90)
    tracker.image=lambda sid:dict(S=np.eye(3),gray=rng.integers(0,256,(100,100),dtype=np.uint8))
    tracker.models={'unowned':dict(folio='f40v')}
    tracker.trusted_outline_origins=set();tracker.owned_patch_boxes={}
    tracker.holder_free=lambda *args:True
    assert tracker.seeds('unowned')==[]
    # A reviewed box licenses its own interior only, not the rest of this photo.
    tracker.owned_patch_boxes={'patch-owned':[[20,20,60,60]]}
    seeds=tracker.seeds('patch-owned')
    assert len(seeds)==1 and seeds[0]['edge'] is None
    assert seeds[0]['origin_box']==[30,30,51,51]
    assert seeds[0]['ownership_basis']=='reviewed_native_patch'


def test_reviewed_surface_patch_cannot_authorize_automatic_physical_edge(bundle):
    layer_bundle(bundle);r=bundle['layer_observations'][0]
    r.update(origin_ownership_basis='reviewed_native_patch',kind='visible_layer_edge',edge='outer',points_native=[[80,20],[80,40]])
    with pytest.raises(EdgeDataError,match='surface patch alone'):validate(bundle)


def test_image_correspondence_without_current_cut_is_validated_but_not_visible(bundle):
    layer_bundle(bundle);r=bundle['layer_observations'][0]
    r.update(kind='tracking_state',visibility='unobserved')
    evidence=r['evidence'];evidence.update(method='automatic_surface_correspondence',
        current_outline_available=False,foreground_ownership_not_checked=True,candidate_patches=evidence.pop('patches'))
    patch=evidence['candidate_patches'][0]
    patch.update(current_foreground_fraction=None,current_outline_available=False,foreground_ownership_not_checked=True)
    assert EdgeAtlas(bundle).layers()==[]
    assert len(EdgeAtlas(bundle).layers(visible_only=False))==1
    patch['ncc']=.7
    with pytest.raises(EdgeDataError,match='NCC, distractor'):validate(bundle)
    patch['ncc']=.97;r['visibility']='visible'
    with pytest.raises(EdgeDataError,match='must remain unobserved'):validate(bundle)
