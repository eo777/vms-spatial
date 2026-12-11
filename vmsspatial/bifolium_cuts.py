"""Paired conjugate-leaf cut comparisons and independent native review notes.

Scores describe draft geometry, not historical order or physical millimetres.
One sheet orientation applies to both conjugates and all four photo faces.
"""
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path

from . import paths
from .page_edges import EdgeDataError

PRODUCT_KEY = 'manuscript/bifolium_cuts.json.gz'
SLOTS = ('Ar', 'Av', 'Br', 'Bv')
MAPPINGS = {
    'direct': dict(zip(SLOTS, SLOTS)),
    'conjugates_exchanged_faces_reversed': dict(zip(SLOTS, ('Bv','Br','Av','Ar'))),
}


def validate(bundle, atlas=None):
    if bundle.get('version') != 1 or bundle.get('transform_kind') != 'shape_comparison_only' or bundle.get('photographic_overlay_allowed') is not False:
        raise EdgeDataError('bifolium cuts: expected explicitly non-photographic shape comparisons')
    sheets = {s['id']:s for s in bundle['sheets']}
    if len(sheets) != len(bundle['sheets']):
        raise EdgeDataError('bifolium cuts: duplicate sheet')
    if atlas is not None:
        atlas = atlas.bundle if hasattr(atlas, 'bundle') else atlas
        for folio, photo in bundle['photos'].items():
            source = atlas['sources'].get(photo['source_id'], {})
            if photo['source_sha256'] != source.get('sha256') or photo['native_size'] != [source.get('width'),source.get('height')]:
                raise EdgeDataError(f'{folio}: comparison photograph differs from atlas')
    ids = set()
    for pair in bundle['pairs']:
        if pair['id'] in ids or pair['sheet_a'] == pair['sheet_b']:
            raise EdgeDataError('bifolium cuts: duplicate or same-sheet pair')
        ids.add(pair['id'])
        if any(s not in sheets or not sheets[s]['eligible'] for s in (pair['sheet_a'],pair['sheet_b'])):
            raise EdgeDataError(f'{pair["id"]}: pair needs two eligible complete sheets')
        for orientation, mapping in MAPPINGS.items():
            values = pair['orientations'][orientation]
            for scale in ('raw','normalized'):
                score = values[scale]
                if score['slot_mapping'] != mapping:
                    raise EdgeDataError(f'{pair["id"]}: independently swapped conjugates are forbidden')
                slots = score['slot_scores']
                if set(slots) != set(SLOTS) or any(isinstance(x,bool) or not math.isfinite(x) or x<0 for x in slots.values()):
                    raise EdgeDataError(f'{pair["id"]}: all four finite face scores required')
                if not math.isclose(score['score'],max(slots.values()),abs_tol=.002):
                    raise EdgeDataError(f'{pair["id"]}: paired score must retain the worst face')


class BifoliumCuts:
    def __init__(self, bundle, atlas=None):
        validate(bundle, atlas)
        self._bundle = deepcopy(bundle)
        self._sheets = {s['id']:s for s in self._bundle['sheets']}

    def sheets(self, *, eligible_only=False):
        return deepcopy([s for s in self._sheets.values() if not eligible_only or s['eligible']])

    def sheet(self, folio_or_sheet):
        if folio_or_sheet in self._sheets:
            return deepcopy(self._sheets[folio_or_sheet])
        found = [s for s in self._sheets.values() if folio_or_sheet in s['face_slots'].values()]
        if len(found) != 1:
            raise EdgeDataError(f'unknown or ambiguous sheet/folio {folio_or_sheet!r}')
        return deepcopy(found[0])

    def within_sheet(self, folio_or_sheet):
        """Conjugate differences and same-leaf recto/verso consistency, separately."""
        sheet = self.sheet(folio_or_sheet)
        return deepcopy(next((r for r in self._bundle['within_sheet'] if r['bifolium']==sheet['id']), None))

    def compare(self, a, b):
        """Return stored orientation alternatives, preserving their a/b direction."""
        a, b = self.sheet(a)['id'], self.sheet(b)['id']
        if a == b:
            raise EdgeDataError('use within_sheet for conjugates of the same sheet')
        return deepcopy(next((p for p in self._bundle['pairs'] if {p['sheet_a'],p['sheet_b']}=={a,b}),None))

    def ranked(self, folio_or_sheet=None, *, scale='normalized', reviewed_only=False, limit=None):
        """Rank nominations; native-reviewed assessments can reject a similarity.

        ``reviewed_only`` means a native assessment exists, not a confirmed match.
        Read native_review_status and the corresponding review conclusions.
        """
        if scale not in ('raw','normalized'):
            raise EdgeDataError('scale must be raw or normalized; neither is millimetres')
        sid = self.sheet(folio_or_sheet)['id'] if folio_or_sheet is not None else None
        reviewed = {r['pair_id'] for r in self._bundle.get('native_reviews',[])}
        rows = [p for p in self._bundle['pairs'] if (sid is None or sid in (p['sheet_a'],p['sheet_b']))
                and (not reviewed_only or p['id'] in reviewed)]
        rows.sort(key=lambda p:p[scale]['score'])
        return deepcopy(rows if limit is None else rows[:limit])

    def native_reviews(self, pair_id=None):
        return deepcopy([r for r in self._bundle.get('native_reviews',[]) if pair_id is None or r['pair_id']==pair_id])


def load(path=None, *, atlas=None):
    path = Path(path) if path is not None else paths.resolve(PRODUCT_KEY)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        return BifoliumCuts(json.load(handle), atlas)
