"""Reusable Herbal artwork masks, source-space outlines and compact comparisons.

These are drawing/paint support masks, not filled botanical silhouettes. The
catalogue distinguishes reviewed historical masks from newer candidates. All
transforms refer to a specific original photograph in its recorded state.
"""
from __future__ import annotations
import argparse,gzip,hashlib,io,json,os
from pathlib import Path
import numpy as np


class IllustrationDataError(ValueError):
    pass


def transform_points(points,matrix):
    p=np.asarray(points,float);m=np.asarray(matrix,float)
    if p.ndim!=2 or p.shape[1]!=2 or m.shape!=(3,3) or not np.isfinite(p).all() or not np.isfinite(m).all() or abs(np.linalg.det(m))<1e-12:
        raise IllustrationDataError('Finite Nx2 points and an invertible 3x3 matrix are required')
    q=np.c_[p,np.ones(len(p))]@m.T
    if np.any(abs(q[:,2])<1e-10):raise IllustrationDataError('Transform reaches projective infinity')
    return q[:,:2]/q[:,2,None]


def _sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class IllustrationLibrary:
    def __init__(self,path=None,*,source_root=None,verify=True):
        if path is None:
            path=os.environ.get('VMS_ILLUSTRATION_MASKS')
        if path is None:
            for root in Path(__file__).resolve().parents:
                candidate=root/'research/bifolium_drift_20261030/msi_parchment/illustration_masks/index.json'
                if candidate.exists():path=candidate;break
        if path is None:
            from .paths import data_dir
            bundled = data_dir() / 'manuscript/illustration_masks/index.json'
            if bundled.is_file():
                path = bundled
        if path is None:raise IllustrationDataError('Pass the illustration_masks directory or set VMS_ILLUSTRATION_MASKS')
        path=Path(path);path=path/'index.json' if path.is_dir() else path
        self.path=path;self.directory=path.parent;self.verify=verify
        self.index=json.loads(path.read_text(encoding='utf-8'))
        if self.index.get('schema')!='voynich.illustration-masks/1':raise IllustrationDataError('Unknown illustration-mask schema')
        self.assets=self.index['assets']
        self.source_root=Path(source_root) if source_root is not None else next((p for p in path.resolve().parents if (p/'research').is_dir()),None)

    def ids(self,*,status=None):
        return [k for k,v in self.assets.items() if status is None or v['status']==status]

    def expand(self,folio):
        if folio in self.assets:return [folio]
        if folio in self.index['faces']:return list(self.index['faces'][folio])
        raise IllustrationDataError('No Herbal illustration mask for '+str(folio))

    def record(self,name):
        if name not in self.assets:
            names=self.expand(name)
            raise IllustrationDataError('Select one panel explicitly: '+', '.join(names))
        return self.assets[name]

    def _file(self,record,kind):
        info=record[kind];path=(self.directory/info['path']).resolve()
        if not path.is_relative_to(self.directory.resolve()):raise IllustrationDataError('Asset path leaves its catalogue directory')
        if self.verify and _sha(path)!=info['sha256']:raise IllustrationDataError('Asset checksum changed: '+str(path))
        return path

    def mask(self,name):
        from PIL import Image
        rec=self.record(name);arr=np.asarray(Image.open(self._file(rec,'mask')).convert('L'))
        if arr.shape!=(rec['mask']['height'],rec['mask']['width']):raise IllustrationDataError('Mask dimensions disagree with catalogue')
        return arr>0

    def outlines(self,name):
        with gzip.open(self._file(self.record(name),'outlines'),'rt',encoding='utf-8') as f:return json.load(f)

    def cutout(self,name):
        from PIL import Image
        return Image.open(self._file(self.record(name),'cutout')).convert('RGBA')

    def to_source(self,name,points):
        return transform_points(points,np.linalg.inv(self.record(name)['mask']['source_to_mask']))

    def to_mask(self,name,points):
        return transform_points(points,self.record(name)['mask']['source_to_mask'])

    def contains_source_points(self,name,points,*,warp='recorded'):
        if warp!='recorded':raise IllustrationDataError('Illustration masks require recorded source-image coordinates, not flat text coordinates')
        rec=self.record(name);p=np.asarray(points,float);q=self.to_mask(name,p);x,y=np.rint(q).astype(int).T
        mask=self.mask(name);valid=(p[:,0]>=0)&(p[:,0]<rec['source']['width'])&(p[:,1]>=0)&(p[:,1]<rec['source']['height'])&(x>=0)&(x<mask.shape[1])&(y>=0)&(y<mask.shape[0])
        result=np.zeros(len(p),bool);result[valid]=mask[y[valid],x[valid]]
        return dict(in_mask=result,covered=valid,mask_xy=q,status=rec['status'])

    def source_path(self,name):
        path=Path(self.record(name)['source']['path'])
        if not path.is_absolute():
            if self.source_root is None:raise IllustrationDataError('Pass source_root to resolve the photograph path')
            path=self.source_root/path
        return path

    def regenerate_cutout(self,name):
        """Rebuild the transparent cutout from the canonical mask and original RGB."""
        import cv2
        from PIL import Image
        rec=self.record(name);path=self.source_path(name)
        if self.verify and _sha(path)!=rec['source']['sha256']:raise IllustrationDataError('Original photograph checksum changed')
        rgb=np.array(Image.open(path).convert('RGB'));mask=self.mask(name)
        matrix=np.asarray(rec['cutout']['source_to_display'],float)
        legacy=rec['status']=='reviewed_legacy'
        if legacy:
            h,w=mask.shape;m=matrix.copy()
            if name.endswith('v'):m=np.array([[-1,0,w-1],[0,1,0],[0,0,1]])@m
            display=cv2.warpPerspective(rgb,m,(w,h),flags=cv2.INTER_AREA,borderValue=(255,255,255))
            if name.endswith('v'):display=display[:,::-1]
            selected=mask
        else:
            w=round(rec['source']['width']*matrix[0,0]);h=round(rec['source']['height']*matrix[1,1])
            display=cv2.warpPerspective(rgb,matrix,(w,h),flags=cv2.INTER_AREA,borderValue=(255,255,255))
            selected=cv2.warpPerspective(mask.astype(np.uint8),matrix@np.linalg.inv(rec['mask']['source_to_mask']),(w,h),flags=cv2.INTER_NEAREST)>0
        box=rec['cutout']['bbox_in_display'];x0,y0,x1,y1=box
        out=np.dstack([display,selected.astype(np.uint8)*255])[y0:y1,x0:x1].copy();out[out[:,:,3]==0,:3]=255
        return Image.fromarray(out)

    def comparison(self,rows,*,pixels_per_mm=2.5,labels=True):
        """Return a PIL image and placement data; newline rows retain their order.

        Every illustration uses the same nominal physical scale. Foldout face
        names expand to their individually registered panels; no stitching.
        """
        from PIL import Image,ImageDraw,ImageFont
        if not np.isfinite(pixels_per_mm) or pixels_per_mm<=0:raise IllustrationDataError('Positive finite scale required')
        expanded=[[n for name in row for n in self.expand(name)] for row in rows]
        if not expanded or any(not r for r in expanded):raise IllustrationDataError('Every comparison row must contain a folio')
        if sum(map(len,expanded))>150:raise IllustrationDataError('Comparison has more than 150 panels')
        pics={}
        for n in {n for row in expanded for n in row}:
            pic=self.cutout(n);ratio=pixels_per_mm/self.record(n)['cutout']['pixels_per_mm']
            pics[n]=pic.resize((max(1,round(pic.width*ratio)),max(1,round(pic.height*ratio))),Image.Resampling.LANCZOS)
        columns=max(map(len,expanded));gap=12;pad=10;label_h=29 if labels else 0
        widths=[max(pics[row[c]].width for row in expanded if len(row)>c)+2*pad for c in range(columns)]
        heights=[max(pics[n].height for n in row)+label_h+2*pad for row in expanded]
        size=(sum(widths)+gap*(columns-1),sum(heights)+gap*(len(heights)-1))
        if size[0]*size[1]>100_000_000:raise IllustrationDataError('Comparison too large; reduce pixels_per_mm or split rows')
        canvas=Image.new('RGB',size,'white');draw=ImageDraw.Draw(canvas)
        try:f=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',21)
        except OSError:
            try:f=ImageFont.truetype('DejaVuSans.ttf',21)
            except OSError:f=ImageFont.load_default()
        placements=[];top=0
        for ri,row in enumerate(expanded):
            left=0
            for ci,n in enumerate(row):
                pic=pics[n];x=left+(widths[ci]-pic.width)//2;y=top+heights[ri]-pad-pic.height
                canvas.paste(pic,(x,y),pic)
                if labels:draw.text((left+widths[ci]//2,top+3),n,font=f,anchor='mt',fill='#243e49')
                placements.append(dict(id=n,row=ri,column=ci,xy=[x,y],size=list(pic.size),status=self.record(n)['status']))
                left+=widths[ci]+gap
            top+=heights[ri]+gap
        return canvas,dict(rows=expanded,pixels_per_mm=pixels_per_mm,placements=placements,dimensions=list(size),
                           catalogue_sha256=_sha(self.path),scale='Common nominal physical scale; no local warp correction.')

    def export_comparison(self,rows,path,*,max_bytes=980000,**kwargs):
        canvas,data=self.comparison(rows,**kwargs);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        if path.suffix.lower() not in ['.jpg','.jpeg']:raise IllustrationDataError('Forum comparison output must be .jpg or .jpeg')
        if max_bytes<10000:raise IllustrationDataError('Byte budget is too small')
        for reduction in [1,.85,.7,.55,.4]:
            im=canvas if reduction==1 else canvas.resize((round(canvas.width*reduction),round(canvas.height*reduction)))
            for q in [95,92,88,84,78]:
                stream=io.BytesIO();im.save(stream,format='JPEG',quality=q,subsampling=0,optimize=True,progressive=True)
                if stream.tell()<=max_bytes:
                    path.write_bytes(stream.getvalue());data.update(output_dimensions=list(im.size),display_reduction=reduction,jpeg_quality=q,bytes=stream.tell(),sha256=_sha(path))
                    path.with_suffix('.json').write_text(json.dumps(data,indent=2),encoding='utf-8');return data
        raise IllustrationDataError('Split this comparison into smaller groups to meet its byte budget')


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--catalogue');sub=ap.add_subparsers(dest='command',required=True)
    ls=sub.add_parser('list');ls.add_argument('--status')
    compare=sub.add_parser('compare');compare.add_argument('--rows',required=True,help='Space/comma-separated folios; semicolons separate rows')
    compare.add_argument('--out',required=True);compare.add_argument('--pixels-per-mm',type=float,default=2.5)
    export=sub.add_parser('regenerate');export.add_argument('folio');export.add_argument('--out',required=True)
    args=ap.parse_args();lib=IllustrationLibrary(args.catalogue)
    if args.command=='list':print('\n'.join(lib.ids(status=args.status)))
    elif args.command=='regenerate':lib.regenerate_cutout(args.folio).save(args.out)
    else:
        rows=[r.replace(',',' ').split() for r in args.rows.split(';')]
        print(json.dumps(lib.export_comparison(rows,args.out,pixels_per_mm=args.pixels_per_mm),indent=2))

if __name__=='__main__':main()
