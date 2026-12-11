"""Unknown ridges and stale source identities must not become owned cuts."""
import copy
import hashlib
import json
import unittest

from vmsspatial.visible_stack import VisibleStack, validate
from vmsspatial.page_edges import EdgeDataError


class VisibleStackTests(unittest.TestCase):
    def setUp(self):
        self.sources = {sid:dict(id=sid, label=label, sha256=digest, width=500, height=800)
                        for sid, label, digest in [('p1', '1v', 'a'*64), ('p2', '2v', 'b'*64)]}
        self.row = dict(id='ridge1', source_id='p2', source_sha256='b'*64,
            native_size=[500,800], frame='image', warp='recorded', points_native=[[100,100],[101,300]],
            owner_folio=None, owner_source_id=None, owner_source_sha256=None,
            identity_status='unknown', cut_status='unverified_ridge', status='provisional',
            visibility='visible', uncertainty_px=4, evidence={'method':'image_ridge'})
        self.bundle = dict(schema_version=1, sources=self.sources, stack_observations=[self.row])
        self.atlas = dict(sources=self.sources, sequences={'v':dict(anchor_source_ids=[],source_ids=['p1','p2'])})

    def named(self):
        self.row.update(owner_folio='f1v', owner_source_id='p1', owner_source_sha256='a'*64,
            identity_status='verified', cut_status='reviewed_cut', status='reviewed',
            lineage=dict(sequence_id='v',source_ids=['p1','p2']),
            evidence=dict(visual_review_basis='Independent native cut and texture review.'))
        self.row['evidence']['native_review']=dict(reason='Native cut review.',reference='proof.json',
            source_sha256='b'*64,owner_source_sha256='a'*64,review_note_sha256='c'*64,proof_sha256='d'*64,
            geometry_sha256=hashlib.sha256(json.dumps(self.row['points_native'],sort_keys=True,separators=(',',':')).encode()).hexdigest())

    def test_unknown_ridge_is_not_default_physical_cut(self):
        study=VisibleStack(self.bundle,self.atlas)
        self.assertEqual(study.observations(),[])
        self.assertEqual(len(study.observations(reviewed_only=False)),1)
        self.assertEqual(study.observations(reviewed_only=False,identified_only=True),[])

    def test_stale_owner_hash_rejected(self):
        self.named();self.row['owner_source_sha256']='c'*64
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)

    def test_reversed_capture_identity_rejected(self):
        self.named();self.atlas['sequences']['v']['source_ids']=['p2','p1']
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)

    def test_bad_frame_and_outside_coordinates_rejected(self):
        for field,value in [('frame','panel'),('points_native',[[20,20],[600,20]])]:
            bad=copy.deepcopy(self.bundle);bad['stack_observations'][0][field]=value
            with self.assertRaises(EdgeDataError):validate(bad,self.atlas)

    def test_review_cannot_promote_without_basis(self):
        self.row.update(status='reviewed',cut_status='reviewed_cut')
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)

    def test_owned_cut_queries_are_separate_and_return_copies(self):
        self.named();study=VisibleStack(self.bundle,self.atlas)
        result=study.observations(source_id='p2',owner_folio='f1v',identified_only=True)
        result[0]['points_native'][0][0]=999
        self.assertEqual(study.observations()[0]['points_native'][0][0],100)

    def test_changed_cut_cannot_reuse_review(self):
        self.named();self.row['points_native'][0][0]+=1
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)

    def test_verified_material_does_not_certify_provisional_lip(self):
        self.named();self.row['cut_status']='provisional_cut'
        study=VisibleStack(self.bundle,self.atlas)
        self.assertEqual(study.observations(identified_only=True),[])
        rows=study.observations(reviewed_only=False,identified_only=True)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['cut_status'],'provisional_cut')

    def test_complete_local_lineage_cannot_hide_a_gap(self):
        self.named();self.row['lineage']['complete']=True
        self.atlas['sequences']['v']['source_ids']=['p1','intervening','p2']
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)
        self.row['lineage']['complete']=False
        validate(self.bundle,self.atlas)

    def surface(self):
        self.named()
        patch=dict(origin_box=[110,100,130,150],current_box=[120,110,140,160],ncc=.7,
            origin_source_sha256='a'*64,current_source_sha256='b'*64)
        review=copy.deepcopy(self.row['evidence']['native_review'])
        review['patch_geometry_sha256']=hashlib.sha256(json.dumps([patch],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        surface=dict(id='surface1',source_id='p2',source_sha256='b'*64,native_size=[500,800],
            origin_source_id='p1',origin_source_sha256='a'*64,folio='f1v',
            frame='image',warp='recorded',kind='exposed_surface',points_native=[],
            status='reviewed',identity_status='verified',visibility_status='verified',visibility='visible',
            lineage=dict(sequence_id='v',source_ids=['p1','p2'],complete=True),
            evidence=dict(patches=[patch],native_review=review))
        self.bundle['stack_observations']=[]
        self.bundle['surface_observations']=[surface]
        return surface

    def test_material_query_does_not_fabricate_a_cut(self):
        self.surface();study=VisibleStack(self.bundle,self.atlas)
        self.assertEqual(study.observations(),[])
        rows=study.surfaces(source_id='p2',owner_folio='f1v')
        self.assertEqual(len(rows),1)
        rows[0]['evidence']['patches'][0]['current_box'][0]=0
        self.assertEqual(study.surfaces()[0]['evidence']['patches'][0]['current_box'][0],120)

    def test_material_review_cannot_move_its_witnesses(self):
        row=self.surface();row['evidence']['patches'][0]['current_box'][0]+=1
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)

    def test_material_geometry_cannot_become_a_line(self):
        row=self.surface();row['points_native']=[[100,100],[100,400]]
        with self.assertRaises(EdgeDataError):validate(self.bundle,self.atlas)


if __name__=='__main__':unittest.main()
