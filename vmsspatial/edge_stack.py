"""Pixel labels on the three closed-book photographs, in native photo coordinates."""
import gzip
import hashlib
import json
from pathlib import Path
import struct

from . import paths

VIEWS = {'head': '11868207', 'tail': '11868208', 'fore': '11868209'}
MASKS = ('ply', 'fold', 'quire', 'bifolium', 'surface', 'void')
TABLES = ('plies', 'sheets', 'voids', 'coverage')
PREFIX = 'manuscript/edge_stack/'


def filename(view, kind):
    if view not in VIEWS or kind not in MASKS + TABLES:
        raise ValueError('Unknown edge view or dataset')
    return f'{view}_{kind}' + ('_mask.png' if kind in MASKS else '.json.gz')


def checked(root, view, kind, entry):
    name = filename(view, kind)
    record = entry['files'][kind]
    raw = (root / name).read_bytes()
    if record['path'] != name or hashlib.sha256(raw).hexdigest() != record['sha256']:
        raise ValueError(f'{name}: incorrect file or checksum')
    if kind in MASKS:
        w, h = entry['size']
        header = (w, h, 16 if kind == 'void' else 8, 0, 0, 0, 0)
        if (raw[:8] != b'\x89PNG\r\n\x1a\n' or len(raw) < 33 or
                struct.unpack('>IIBBBBB', raw[16:29]) != header):
            raise ValueError(f'{name}: incorrect size, depth or PNG type')
    return raw


def inventory(root, exterior):
    """Read only the files indexed for the released exterior tracings."""
    files = {'index.json': (root / 'index.json').read_bytes()}
    index = json.loads(files['index.json'])
    if index['schema'] != 'voynich.edge-stack/1' or set(index['views']) != set(VIEWS):
        raise ValueError('Incomplete edge stack')
    for view, image_id in VIEWS.items():
        entry = index['views'][view]
        if entry['image_id'] != image_id or entry['trace'] != exterior[view]:
            raise ValueError(f'{view}: photograph or trace changed. Rebuild the edge masks before publishing.')
        for kind in MASKS + TABLES:
            files[filename(view, kind)] = checked(root, view, kind, entry)
    return files


class EdgeView:
    """One end view. Zero is unassigned. Leaf values equal strip index plus one."""

    def __init__(self, view, root):
        if view not in VIEWS:
            raise ValueError('Use head, tail or fore')
        self.view, self.root = view, root
        self.info = json.loads((root / 'index.json').read_bytes())['views'][view]
        self.strips = {s['index'] + 1: s for s in self.table('plies')['strips']}

    def path(self, kind):
        checked(self.root, self.view, kind, self.info)
        return self.root / filename(self.view, kind)

    def table(self, kind):
        if kind not in TABLES:
            raise ValueError('Expected plies, sheets, voids or coverage')
        return json.loads(gzip.decompress(checked(self.root, self.view, kind, self.info)))

    def mask(self, kind):
        """Read a label plane without converting 16-bit void IDs to grey levels."""
        from PIL import Image
        import numpy as np
        if kind not in MASKS:
            raise ValueError('Expected an exterior mask')
        with Image.open(self.path(kind)) as im:
            return np.array(im, dtype='uint16' if kind == 'void' else 'uint8')

    def leaf_mask(self, folio, *, ply=None, folds=True):
        """Boolean mask of one leaf or panel. A hidden leaf can have no pixels."""
        import numpy as np
        ids = [i for i, s in self.strips.items() if s['folio'] == folio and (ply is None or s['ply'] == ply)]
        if not ids:
            raise KeyError((folio, ply))
        owner = self.mask('ply')
        if folds:
            owner |= self.mask('fold')  # the two planes are disjoint
        return np.isin(owner, ids)


def load(view, root=None):
    return EdgeView(view, Path(root) if root else paths.data_dir() / PREFIX)
