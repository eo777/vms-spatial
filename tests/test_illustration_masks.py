"""Consumer tests use a tiny independent catalogue, including a reflected frame."""
import gzip,hashlib,json
import numpy as np
import pytest
from vmsspatial.illustration_masks import IllustrationLibrary,IllustrationDataError,transform_points
Image=pytest.importorskip('PIL.Image')


@pytest.fixture
def library(tmp_path):
    assets={}
    for name,w,ppm,m in [('f1r',8,2,[[.5,0,0],[0,.5,0],[0,0,1]]),
                         ('f2v1',16,4,[[-.5,0,15],[0,.5,0],[0,0,1]]),
                         ('f2v2',8,2,[[.5,.03,0],[0,.5,0],[.001,0,1]])]:
        mask=np.full((10,w),255,np.uint8);mask[3:6,3:5]=0
        rgba=np.zeros((10,w,4),np.uint8);rgba[:,:,:3]=[30,130,60];rgba[:,:,3]=mask
        mp=tmp_path/(name+'_mask.png');cp=tmp_path/(name+'_rgba.png');op=tmp_path/(name+'.json.gz')
        Image.fromarray(mask).save(mp);Image.fromarray(rgba).save(cp)
        with gzip.open(op,'wt') as f:json.dump({'contours':[{'hole':True,'mask_xy':[[3,3],[4,5]]}]},f)
        def asset(path):return dict(path=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        assets[name]=dict(id=name,status='screened_envelope',source=dict(path='source.jpg',width=50,height=50),
            mask=dict(**asset(mp),width=w,height=10,source_to_mask=m),outlines=asset(op),
            cutout=dict(**asset(cp),width=w,height=10,pixels_per_mm=ppm))
    (tmp_path/'index.json').write_text(json.dumps(dict(schema='voynich.illustration-masks/1',assets=assets,faces={'f1r':['f1r'],'f2v':['f2v2','f2v1']})))
    return IllustrationLibrary(tmp_path,source_root=tmp_path)


def test_holes_frames_and_foldout_order(library):
    assert library.expand('f2v')==['f2v2','f2v1']
    with pytest.raises(IllustrationDataError,match='explicitly'):library.record('f2v')
    with pytest.raises(IllustrationDataError,match='No Herbal'):library.record('f12r')
    for n in library.ids():
        points=np.array([[1,1],[3,4],[6,8]],float)
        source=library.to_source(n,points)
        assert np.allclose(library.to_mask(n,source),points,atol=1e-10)
        assert library.contains_source_points(n,source)['in_mask'].tolist()==[True,False,True]
        assert library.outlines(n)['contours'][0]['hole']
    assert library.contains_source_points('f1r',[[-4,0],[400,0]])['covered'].tolist()==[False,False]
    with pytest.raises(IllustrationDataError,match='not flat'):library.contains_source_points('f1r',[[0,0]],warp='flat')


def test_common_scale_order_and_forum_budget(library,tmp_path):
    pic,meta=library.comparison([['f1r','f2v1'],['f2v']],pixels_per_mm=2)
    assert meta['rows']==[['f1r','f2v1'],['f2v2','f2v1']]
    assert [r['id'] for r in meta['placements']]==['f1r','f2v1','f2v2','f2v1']
    assert meta['placements'][0]['size'][0]==meta['placements'][1]['size'][0]==8
    assert [r['size'][1] for r in meta['placements'][:2]]==[10,5]
    path=tmp_path/'forum.jpg';m=library.export_comparison([['f1r','f2v']],path,max_bytes=10000)
    assert path.stat().st_size==m['bytes']<10000
    assert path.with_suffix('.json').exists()
    with pytest.raises(IllustrationDataError):library.comparison([[]])


def test_corrupt_assets_fail_before_use(library):
    p=library.directory/library.record('f1r')['mask']['path'];p.write_bytes(p.read_bytes()+b'changed')
    with pytest.raises(IllustrationDataError,match='checksum'):library.mask('f1r')
    library.record('f1r')['cutout']['path']='../outside.png'
    with pytest.raises(IllustrationDataError,match='leaves'):library.cutout('f1r')


def test_invalid_transforms_are_rejected():
    for m in [np.zeros((3,3)),np.eye(2)]:
        with pytest.raises(IllustrationDataError):transform_points([[1,2]],m)
    with pytest.raises(IllustrationDataError):transform_points([[np.nan,0]],np.eye(3))
