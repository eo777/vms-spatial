import copy
import unittest

import numpy as np

from vmsspatial import cut_profiles as cp
from vmsspatial.page_edges import EdgeDataError


def profile(*, notch=0., matrix=None, name='p'):
    y = np.linspace(0, 1000, 321)
    outer = np.c_[700 - notch * np.exp(-((y - 300) / 70) ** 2), y]
    curves = dict(top=np.c_[np.linspace(0, 700, 321), np.zeros(321)], outer=outer,
                  bottom=np.c_[np.linspace(0, 700, 321), np.full(321, 1000)], fold=np.c_[np.zeros(321), y])
    matrix = np.eye(3) if matrix is None else matrix
    source_edges = {e: {'points_native': cp.transform(p, matrix).tolist()} for e, p in curves.items()}
    frame, height = cp.independent_frame(source_edges)
    edges = {}
    for e, source in source_edges.items():
        shaped = cp.sample_path(cp.transform(source['points_native'], frame), e)
        edges[e] = dict(edge=e, points_native=cp.transform(shaped, np.linalg.inv(frame)).tolist(),
                        points_profile=shaped.tolist(), supported_spans=[], boundary_role='visible_binding_entry' if e == 'fold' else 'visible_cut_contour')
    return dict(id=name, folio='f1r', physical_leaf_id='f1', source_id='source', source_sha256='a'*64,
                native_size=[2000, 2000], comparison_eligible=True, reference_height_native=height,
                native_to_profile=frame.tolist(), edges=edges)


def span(edge, first, last, *, offset=0, status='provisional'):
    points = np.asarray(edge['points_profile'])[first:last + 1].copy()
    points[:, 0] += offset
    return dict(id='span', source_id='source', source_sha256='a'*64, points_native=points.tolist(),
                points_profile=points.tolist(), status=status, uncertainty_profile=1,
                evidence_ref={'observation_id':'measurement'})


class CutProfilesTests(unittest.TestCase):
    def test_independent_rotation_scale_translation_preserves_shape(self):
        angle = .12
        matrix = np.array([[1.2*np.cos(angle), -1.2*np.sin(angle), 300],
                           [1.2*np.sin(angle), 1.2*np.cos(angle), 200], [0,0,1]])
        a, b = profile(notch=40), profile(notch=40, matrix=matrix)
        self.assertAlmostEqual(cp.compare(a,b)['score'], 0, places=5)

    def test_opposite_face_reflects_in_its_own_frame(self):
        a = profile(notch=35)
        b = profile(notch=35, matrix=np.array([[-1,0,1200],[0,1,100],[0,0,1]]))
        self.assertAlmostEqual(cp.compare(a,b)['score'], 0, places=5)

    def test_notch_is_not_fitted_away(self):
        value = cp.compare(profile(notch=40), profile(), 'outer')
        self.assertGreater(value['shape_residual_rms'], 8)
        self.assertGreater(value['score'], 8)

    def test_two_straight_edges_are_generic(self):
        value = cp.compare(profile(), profile(), 'outer')
        self.assertFalse(value['distinctive'])
        self.assertIsNone(value['supported_score'])

    def test_short_corner_difference_is_reported(self):
        a,b=profile(),profile()
        points=np.asarray(b['edges']['outer']['points_profile'])
        points[-10:,0]-=np.linspace(0,40,10)
        b['edges']['outer']['points_profile']=points.tolist()
        result=cp.compare(a,b,'outer')
        self.assertGreater(result['shape_residual_max'],30)
        self.assertGreater(result['tangent_mismatch_p95_degrees'],0)
        self.assertGreater(result['score'],result['shape_residual_rms']+8)

    def test_observed_span_changes_ranking_geometry(self):
        a,b=profile(),profile(notch=30)
        e=a['edges']['outer']
        e['supported_spans']=[span(b['edges']['outer'],0,320)]
        self.assertAlmostEqual(cp.compare(a,b,'outer')['score'],0,places=5)

    def test_recorded_hidden_region_cannot_drive_match(self):
        a,b=profile(),profile()
        points=np.asarray(b['edges']['outer']['points_profile'])
        points[100:180,0]-=100
        b['edges']['outer']['points_profile']=points.tolist()
        for row in (a,b):
            row['edges']['outer']['uncertain_profile_intervals']=[[300,600]]
        result=cp.compare(a,b,'outer')
        self.assertEqual(result['shape_residual_rms'],0)
        self.assertEqual(result['boundary_rms'],0)
        self.assertGreater(result['excluded_uncertain_samples'],80)

    def test_no_score_when_recorded_uncertainty_covers_all(self):
        a,b=profile(),profile()
        a['edges']['outer']['uncertain_profile_intervals']=[[0,1000]]
        with self.assertRaises(EdgeDataError):cp.compare(a,b,'outer')

    def test_shape_discovery_retains_uncertain_cut_without_promoting_it(self):
        a,b=profile(notch=40),profile(notch=40)
        a['edges']['outer']['uncertain_profile_intervals']=[[0,1000]]
        result=cp.compare(a,b,'outer',basis='shape')
        self.assertEqual(result['score'],0)
        self.assertEqual(result['comparison_basis'],'complete_profile_shape')
        self.assertEqual(result['common_draft_or_observed_fraction'],1)
        self.assertEqual(result['common_confident_fraction'],0)
        self.assertEqual(result['uncertain_samples_included'],321)
        self.assertEqual(result['common_supported_fraction'],0)
        self.assertIsNone(result['supported_score'])
        self.assertEqual(result['status'],'draft_comparison')
        with self.assertRaises(EdgeDataError):cp.compare(a,b,'outer',basis='confidence')
        self.assertEqual(a['edges']['outer']['supported_spans'],[])

    def test_shape_discovery_compares_features_even_inside_uncertain_interval(self):
        a,b=profile(notch=40),profile()
        for row in (a,b):row['edges']['outer']['uncertain_profile_intervals']=[[0,600]]
        self.assertGreater(cp.compare(a,b,'outer',basis='shape')['shape_residual_max'],35)
        self.assertLess(cp.compare(a,b,'outer',basis='confidence')['shape_residual_max'],.01)
        result=cp.compare(a,b,basis='shape')
        self.assertEqual(result['comparison_basis'],'complete_profile_shape')
        self.assertEqual(set(result['edges']),{'top','outer','bottom'})

    def test_discovery_and_confidence_rankings_are_separate(self):
        a,b,c=profile(name='a',notch=40),profile(name='b',notch=40),profile(name='c')
        a['edges']['outer']['uncertain_profile_intervals']=[[0,1000]]
        bundle=dict(schema_version=1,transform_kind='independent_page_shape_frame',photographic_overlay_allowed=False,
                    profiles=[a,b,c],sources={'source':dict(sha256='a'*64,width=2000,height=2000)},rankings={})
        lib=cp.CutProfiles(bundle)
        self.assertEqual(lib.ranked('a',edge='outer',basis='confidence'),[])
        self.assertEqual(lib.ranked('a',edge='outer',basis='shape')[0]['profile_id'],'b')
        self.assertEqual(lib.ranked('a',edge='outer',basis='shape',supported_only=True),[])
        with self.assertRaises(EdgeDataError):lib.ranked('a',basis='unknown')

    def test_gaps_are_not_interpolated_between_spans(self):
        e = profile()['edges']['outer']
        e['supported_spans'] = [span(e,10,30),span(e,270,290)]
        values,_ = cp.supported_values(e)
        self.assertTrue(np.isnan(values[31:270]).all())
        self.assertEqual(np.isfinite(values).sum(),42)

    def test_conflicting_observations_remain_unknown(self):
        e = profile()['edges']['outer']
        e['supported_spans'] = [span(e,10,70),span(e,20,60,offset=10)]
        values,conflict = cp.supported_values(e)
        self.assertTrue(conflict[20:61].all())
        self.assertTrue(np.isnan(values[20:61]).all())

    def test_supported_metric_requires_shared_extent(self):
        a,b = profile(),profile()
        a['edges']['outer']['supported_spans']=[span(a['edges']['outer'],0,120)]
        b['edges']['outer']['supported_spans']=[span(b['edges']['outer'],200,320)]
        self.assertIsNone(cp.compare(a,b,'outer')['supported_score'])
        b['edges']['outer']['supported_spans']=[span(b['edges']['outer'],0,120)]
        self.assertEqual(cp.compare(a,b,'outer')['supported_score'],0)

    def test_provisional_spans_never_count_as_reviewed(self):
        e = profile()['edges']['outer']
        e['supported_spans'] = [span(e,0,320)]
        values,_=cp.supported_values(e,reviewed_only=True)
        self.assertTrue(np.isnan(values).all())

    def test_binding_is_not_a_cut_score(self):
        with self.assertRaises(EdgeDataError):
            cp.compare(profile(),profile(),'fold')

    def test_source_and_anisotropic_transform_rejected(self):
        row=profile()
        bundle=dict(schema_version=1,transform_kind='independent_page_shape_frame',photographic_overlay_allowed=False,
                    profiles=[row],sources={'source':dict(sha256='a'*64,width=2000,height=2000)},rankings={})
        cp.validate(bundle)
        wrong=copy.deepcopy(bundle);wrong['profiles'][0]['source_sha256']='b'*64
        with self.assertRaises(EdgeDataError):cp.validate(wrong)
        wrong=copy.deepcopy(bundle);wrong['profiles'][0]['native_to_profile'][0][0]*=1.1
        with self.assertRaises(EdgeDataError):cp.validate(wrong)

    def test_paired_sheet_keeps_worst_face_and_one_orientation(self):
        rows=[]
        for leaf in range(1,5):
            for face in 'rv':
                folio=f'f{leaf}{face}'
                row=profile(name=folio,notch=80 if folio=='f4v' else 0)
                row.update(folio=folio,physical_leaf_id=f'f{leaf}',bifolium='A:1-2' if leaf<=2 else 'B:3-4')
                rows.append(row)
        bundle=dict(schema_version=1,transform_kind='independent_page_shape_frame',photographic_overlay_allowed=False,
                    profiles=rows,sources={'source':dict(sha256='a'*64,width=2000,height=2000)},rankings={})
        library=cp.CutProfiles(bundle)
        result=library.paired_sheets('f1r',edge='outer')[0]
        self.assertGreater(result['score'],20)
        for mode in result['orientations'].values():
            self.assertEqual(mode['score'],max(r['score'] for r in mode['face_scores'].values()))
        self.assertEqual(result['orientations']['conjugates_exchanged_faces_reversed']['slot_mapping'],
                         {'Ar':'Bv','Av':'Br','Br':'Av','Bv':'Ar'})


if __name__=='__main__':unittest.main()
