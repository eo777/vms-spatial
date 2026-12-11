import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from vmsspatial import foldout_geometry as fg
from vmsspatial import cut_profiles as cp
from vmsspatial.page_edges import EdgeDataError


def rectangle(x0, y0, x1, y1):
    return [[x0,y0],[x1,y0],[x1,y1],[x0,y1],[x0,y0]]


def fixture():
    source = dict(id='yale:1006231', sha256='a'*64, width=200, height=200)
    roles = dict(top='internal_crease',right='binding_entry',bottom='visible_cut_contour',left='visible_cut_contour')
    row = dict(id='foldout:1006231', source_id=source['id'], source_sha256=source['sha256'],
               frame='image', warp='recorded', native_size=[200,200],
               label='fRos · f85v / f86r', aliases=['fRos','f85v','f86r'],
               outline_ref=dict(path='full_outlines.json',id='complex:1006231:1'),
               outer_contour_native=rectangle(10,10,190,190),
               folds=[dict(id='binding-lower',role='binding_entry',status='approximate',
                           points_native=[[70,100],[70,190]],provenance=dict(method='toolkit_seed')),
                      dict(id='crease-upper',role='internal_crease',status='approximate',
                           points_native=[[70,10],[70,100]],provenance=dict(method='toolkit_seed'))],
               panels=[dict(folio='f85v2',physical_leaf_id='f85',face='v',polygon_native=rectangle(10,10,70,100),boundary_roles=roles),
                       dict(folio='f85v1',physical_leaf_id='f85',face='v',polygon_native=rectangle(10,100,70,190),boundary_roles=roles),
                       dict(folio='f86r3',physical_leaf_id='f86',face='r',polygon_native=rectangle(70,100,190,190),boundary_roles=roles)])
    bundle = dict(schema_version=1,frame='image',warp='recorded',sheet_id='N:85-86',
                  sources={source['id']:source},observations=[row])
    return bundle


def profiles_fixture():
    geometry = fixture()
    row = geometry['observations'][0]
    paths = dict(top=[[10,10],[190,10]], outer=[[190,10],[190,190]],
                 bottom=[[10,190],[190,190]], fold=[[10,10],[10,190]])
    profile = dict(id='profile:complex:1006231:1', folio=None, physical_leaf_id=None,
                   source_id=row['source_id'],source_sha256=row['source_sha256'],native_size=[200,200],
                   native_to_profile=[[1,0,0],[0,1,0],[0,0,1]], comparison_eligible=False,
                   normalization_basis='legacy_envelope_frame_not_binding',
                   page_aliases=['fRos','f85v','f86r','f85v1','f85v2','f86r3'],
                   foldout_geometry=row,
                   edges={key:dict(edge=key,points_native=value,points_profile=value,supported_spans=[])
                          for key,value in paths.items()})
    return dict(schema_version=1,transform_kind='independent_page_shape_frame',photographic_overlay_allowed=False,
                sources=geometry['sources'],profiles=[profile],leaf_profiles=[],rankings={})


class FoldoutGeometryTests(unittest.TestCase):
    def test_named_face_returns_only_its_panels_in_original_source(self):
        library = fg.FoldoutGeometry(fixture())
        result = library.page('f85v')
        self.assertEqual(len(result),1)
        self.assertEqual([p['folio'] for p in result[0]['panels']],['f85v2','f85v1'])
        self.assertEqual(result[0]['source_id'],'yale:1006231')
        self.assertFalse(result[0]['complete_free_cut'])
        self.assertEqual(result[0]['outer_contour_native'],fixture()['observations'][0]['outer_contour_native'])
        self.assertEqual(len(library.page('fRos')[0]['panels']),3)
        self.assertEqual(len(library.page('f85')[0]['panels']),2)
        self.assertEqual(library.page('f86r3')[0]['panels'][0]['physical_leaf_id'],'f86')

    def test_lower_binding_and_upper_crease_remain_distinct(self):
        row = fg.FoldoutGeometry(fixture()).photograph('1006231')
        binding, crease = row['folds']
        self.assertEqual(binding['role'],'binding_entry')
        self.assertEqual(binding['points_native'][0][1],100)
        self.assertEqual(crease['role'],'internal_crease')
        self.assertEqual(crease['points_native'][-1][1],100)
        row['folds'][0]['role'] = 'visible_cut_contour'
        self.assertEqual(fg.FoldoutGeometry(fixture()).photograph('yale:1006231')['folds'][0]['role'],'binding_entry')

    def test_rejects_wrong_frame_stale_hash_size_and_outside_geometry(self):
        changes = [lambda b:b.update(frame='sheet'),
                   lambda b:b['observations'][0].update(warp='flat'),
                   lambda b:b['observations'][0].update(source_sha256='b'*64),
                   lambda b:b['observations'][0].update(native_size=[100,200]),
                   lambda b:b['observations'][0]['folds'][0].update(points_native=[[70,100],[70,220]])]
        for change in changes:
            data=fixture(); change(data)
            with self.subTest(change=change),self.assertRaises(EdgeDataError):fg.validate(data)
        data=fixture(); atlas=copy.deepcopy(data); atlas['sources']['yale:1006231']['sha256']='b'*64
        with self.assertRaises(EdgeDataError):fg.validate(data,atlas)

    def test_rejects_fold_as_cut_and_unearned_exact_status(self):
        for change in [dict(role='visible_cut_contour'),dict(status='reviewed'),dict(provenance={})]:
            data=fixture(); data['observations'][0]['folds'][0].update(change)
            with self.subTest(change=change),self.assertRaises(EdgeDataError):fg.validate(data)
        data=fixture(); data['observations'][0]['panels'][0]['comparison_eligible']=True
        with self.assertRaises(EdgeDataError):fg.validate(data)

    def test_rejects_open_or_ambiguous_panel_geometry(self):
        data=fixture(); data['observations'][0]['panels'][0]['polygon_native'].pop()
        with self.assertRaises(EdgeDataError):fg.validate(data)
        data=fixture(); data['observations'][0]['panels'][1]['folio']='f85v2'
        with self.assertRaises(EdgeDataError):fg.validate(data)
        for field in ['folds','panels']:
            data=fixture(); data['observations'][0][field]=[]
            with self.subTest(field=field),self.assertRaises(EdgeDataError):fg.validate(data)

    def test_loads_compact_product_and_defensively_copies(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'foldout.json.gz'
            with gzip.open(path,'wt',encoding='utf-8') as handle:json.dump(fixture(),handle)
            library=fg.load(path)
            rows=library.observations(); rows[0]['label']='changed'
            self.assertEqual(library.photograph('foldout:1006231')['label'],'fRos · f85v / f86r')
            with self.assertRaises(EdgeDataError):library.page('f99r')

    def test_profile_aliases_discover_photo_without_creating_free_cut_leaf(self):
        library=cp.CutProfiles(profiles_fixture())
        self.assertEqual(library.profile('fRos')['id'],library.profile('f85v')['id'])
        self.assertEqual(library.profile('f85v2')['id'],library.profile('f86r')['id'])
        self.assertFalse(library.profile('f85v')['comparison_eligible'])
        self.assertEqual(library.profiles('f85v',eligible_only=True),[])
        with self.assertRaises(EdgeDataError):library.compare('f85v','f86r')
        with self.assertRaises(EdgeDataError):library.leaf('f85')

    def test_profile_refuses_stale_supplement_and_binding_frame_promotion(self):
        data=profiles_fixture();data['profiles'][0]['foldout_geometry']['source_sha256']='b'*64
        with self.assertRaises(EdgeDataError):cp.CutProfiles(data)
        for change in [dict(comparison_eligible=True),dict(normalization_basis='binding')]:
            data=profiles_fixture();data['profiles'][0].update(change)
            with self.subTest(change=change),self.assertRaises(EdgeDataError):cp.CutProfiles(data)


if __name__ == '__main__':unittest.main()
