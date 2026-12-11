"""Paired sheet comparisons cannot cherry-pick faces or invent metric units."""
import copy
import unittest
from vmsspatial.bifolium_cuts import BifoliumCuts, MAPPINGS, validate
from vmsspatial.page_edges import EdgeDataError


class BifoliumCutTests(unittest.TestCase):
    def setUp(self):
        sheets=[dict(id=s,eligible=True,face_slots={k:'f'+str(n)+(k[-1]) for k,n in zip(('Ar','Av','Br','Bv'),leaves)})
                for s,leaves in [('A',[1,1,2,2]),('B',[3,3,4,4])]]
        orientations={m:{scale:dict(score=4.,slot_mapping=mapping,
             slot_scores=dict(zip(('Ar','Av','Br','Bv'),[1.,2.,3.,4.])))
             for scale in ('raw','normalized')} for m,mapping in MAPPINGS.items()}
        pair=dict(id='A__B',sheet_a='A',sheet_b='B',orientations=orientations,
                  raw=dict(score=4.),normalized=dict(score=4.),status='provisional')
        self.bundle=dict(version=1,transform_kind='shape_comparison_only',photographic_overlay_allowed=False,
            sheets=sheets,photos={},pairs=[pair],within_sheet=[],native_reviews=[])

    def test_good_face_cannot_hide_bad_face(self):
        self.bundle['pairs'][0]['orientations']['direct']['normalized']['score']=2.5
        with self.assertRaises(EdgeDataError):validate(self.bundle)

    def test_conjugate_assignment_is_one_sheet_orientation(self):
        self.bundle['pairs'][0]['orientations']['direct']['raw']['slot_mapping']={'Ar':'Ar','Av':'Av','Br':'Ar','Bv':'Av'}
        with self.assertRaises(EdgeDataError):validate(self.bundle)

    def test_shape_matrix_is_not_photographic_overlay(self):
        self.bundle['photographic_overlay_allowed']=True
        with self.assertRaises(EdgeDataError):validate(self.bundle)

    def test_no_unreviewed_rank_becomes_reviewed_match(self):
        study=BifoliumCuts(self.bundle)
        self.assertEqual(study.ranked(reviewed_only=True),[])
        self.assertEqual(len(study.ranked()),1)
        self.assertEqual(study.sheet('f2v')['id'],'A')
        with self.assertRaises(EdgeDataError):study.ranked(scale='mm')

    def test_comparison_order_and_copies_remain_explicit(self):
        study=BifoliumCuts(self.bundle)
        pair=study.compare('B','A')
        self.assertEqual((pair['sheet_a'],pair['sheet_b']),('A','B'))
        pair['sheet_a']='changed'
        self.assertEqual(study.compare('A','B')['sheet_a'],'A')


if __name__=='__main__':unittest.main()
