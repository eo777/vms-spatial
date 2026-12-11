"""The toolkit's source-native page masks, damage observations and closed-book surfaces."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import struct
from tempfile import NamedTemporaryFile

from . import paths

OBJECT = re.compile(r'objects/([a-f0-9]{64})\.(png|json\.gz)\Z')
MASK_ROLES = ('envelope_mask', 'panel_envelope', 'boundary_uncertainty_mask', 'panel_boundary_uncertainty_mask')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':')).encode()


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
        except BaseException:
            file.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def put(root, data, suffix='json.gz'):
    if suffix == 'json.gz':
        packed = io.BytesIO()
        with gzip.GzipFile(fileobj=packed, mode='wb', compresslevel=9, mtime=0) as stream:
            stream.write(json_bytes(data))
        data = packed.getvalue()
    ref = 'objects/' + digest(data) + '.' + suffix
    if not (root / ref).is_file() or digest((root / ref).read_bytes()) != digest(data):
        write_atomic(root / ref, data)
    return ref


def read_object(root, ref):
    match = OBJECT.fullmatch(ref)
    if not match:
        raise ValueError('Invalid physical asset reference: ' + str(ref))
    raw = (root / ref).read_bytes()
    if digest(raw) != match[1]:
        raise ValueError('Physical asset checksum mismatch: ' + ref)
    return json.loads(gzip.decompress(raw)) if match[2] == 'json.gz' else raw


def references(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)
    elif isinstance(value, str) and value.startswith('objects/'):
        yield value


def inventory(root, index):
    """Verify and enumerate precisely the transitive assets of this release."""
    if index.get('schema') != 1 or not all(isinstance(index.get(k), dict) for k in
            ('captures', 'folios', 'surfaces', 'exterior', 'mask_paths')):
        raise ValueError('Incomplete physical collection index')
    captures = {ref:sid for sid, ref in index['captures'].items()}
    surfaces = {ref:leaf for leaf, ref in index['surfaces'].items()}
    if any(sid not in index['captures'] for ids in index['folios'].values() for sid in ids):
        raise ValueError('Folio references an unknown capture')
    if any(not OBJECT.fullmatch(ref) for ref in [*captures, *surfaces, *index['mask_paths'].values(),
                                                  *index['exterior'].values(), index['model_recipe']]):
        raise ValueError('Invalid release object reference')
    dimensions = {}
    expected = {}
    pending = set(references(index))
    seen = set()
    while pending:
        ref = pending.pop()
        data = read_object(root, ref)
        if ref in captures:
            if data['source_id'] != captures[ref]:
                raise ValueError('Physical capture identity mismatch')
            masks = [asset for c in data['components'] for asset in c['masks'].values()]
            if data.get('union'):
                masks.append(data['union'])
            for asset in masks:
                size = tuple(asset['size'])
                if expected.setdefault(asset['asset'], size) != size:
                    raise ValueError('Conflicting mask dimensions')
        if ref in surfaces and data['leaf'] != surfaces[ref]:
            raise ValueError('Physical surface identity mismatch')
        if ref.endswith('.png'):
            if data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR' or len(data) < 24:
                raise ValueError('Invalid mask PNG: ' + ref)
            dimensions[ref] = struct.unpack('>II', data[16:24])
        seen.add(ref)
        if ref.endswith('.json.gz'):
            pending.update(set(references(data)) - seen)
    if any(dimensions.get(ref) != size for ref,size in expected.items()):
        raise ValueError('Physical mask dimensions disagree with its capture')
    return sorted(seen)


def default_root():
    return paths.data_dir() / 'manuscript' / 'physical'


class PhysicalData:
    def __init__(self, root, index=None):
        self.root = Path(root)
        self.index = json.loads((self.root / 'index.json').read_bytes()) if index is None else index
        if self.index.get('schema') != 1:
            raise ValueError('Unsupported physical data schema')

    def capture(self, source_id):
        return read_object(self.root, self.index['captures'][source_id])

    def captures(self, folio):
        return [self.capture(sid) for sid in self.index['folios'].get(folio, [])]

    def observations(self, folio):
        return [row for capture in self.captures(folio) for row in capture['damage']
                if row['folio'] == folio]

    def surface(self, leaf):
        """Grid in leaf mm, positive z toward the back cover. None outside coverage."""
        ref = self.index['surfaces'].get(leaf)
        return read_object(self.root, ref) if ref else None

    def mask(self, folio, *, source_id=None, component_id=None, role='envelope_mask'):
        """Return a verified PNG path, transform, source and component metadata."""
        if role not in MASK_ROLES:
            raise ValueError('Unknown mask role: ' + role)
        matches = []
        for cap in self.captures(folio):
            if source_id and cap['source_id'] != source_id:
                continue
            for surface in cap['components']:
                if component_id and surface['id'] != component_id:
                    continue
                if not component_id and len(cap['components']) > 1 and surface.get('folio') != folio:
                    continue
                if role in surface['masks']:
                    asset = surface['masks'][role]
                    read_object(self.root, asset['asset'])
                    matches.append(dict(asset, path=self.root / asset['asset'], component_id=surface['id'],
                                        source_id=cap['source_id'], source_sha256=cap['source_sha256']))
        if len(matches) != 1:
            raise ValueError(f'{len(matches)} matching masks for {folio}; specify source, component and role')
        return matches[0]


def load(path=None):
    root = Path(path) if path is not None else default_root()
    return PhysicalData(root.parent if root.name == 'index.json' else root)
