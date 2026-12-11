# Visible margin leaves and paired bifolium cuts

These companion products preserve observed geometry, proposed leaf identity,
and native review separately. They supplement `page_edges`; they do not replace
sampling masks or certify the complete draft outlines.

## Visible underlying leaves

```python
from vmsspatial import page_edges, visible_stack
atlas = page_edges.load()
stack = visible_stack.load(atlas=atlas)
spans = stack.observations(source_id='yale:1006154')  # reviewed cuts in f41r
all_f42 = stack.observations(owner_folio='f42r', identified_only=True)
coverage = stack.assessment('yale:1006154')
material = stack.surfaces(source_id='yale:1006133')  # identified patches on f30v
```

Defaults return reviewed physical spans, excluding foreground birth records.
`reviewed_only=False` explicitly includes provisional named spans and any
unknown ridges in the supplied product. An image ridge is not automatically a
physical cut: inspect `cut_status`. `identity_status` separately records an
unknown, provisional or native-reviewed owner. A verified surface witness does
not promote a nearby unreviewed edge.

`status='reviewed'` means the record was inspected. A reviewed record may still
have `cut_status='provisional_cut'`: f24v's material identity is supported through
f25v–f30v, while the locally observed lip retains a 12-pixel uncertainty corridor.
Use `reviewed_only=False, identified_only=True` to retrieve these separately
from reviewed physical cuts. The viewer displays verified surface witness boxes
by default and exposes provisional cut lines only when explicitly enabled.

Each span has a source ID/hash, native size and native `[x,y]` points. Separate
spans remain separate across holders, uncertain junctions and hidden intervals.
The owner identifies the original leaf, not whichever photograph last matched a
patch. Cover-order lineage and the predecessor establishing new material remain
explicit. An absent match means unresolved tracking, not physical absence.

`include_foreground=True` exposes first-appearance cut records. First appearance
alone is not ownership: an older layer may first become visible later. Review
must inspect the cut, material on both sides and subsequent correspondence.
Validation checks declared evidence and coordinate bindings, not the truth of
image interpretation. Reviews in this study are agent inspections, not human
certification or exact physical measurements.

## Same-sheet and paired-sheet comparisons

```python
from vmsspatial import bifolium_cuts
cuts = bifolium_cuts.load(atlas=atlas)
sheet = cuts.sheet('f5r')                    # A:4-5
within = cuts.within_sheet('A:4-5')          # conjugates and r/v checks
pair = cuts.compare('A:4-5', 'G:52-53')      # both conjugate leaves
queue = cuts.ranked('A:4-5', scale='normalized', limit=10)
review = cuts.native_reviews(pair['id'])
```

The existing physical map defines 52 sheets. The ordinary pass has 41 complete
sheets with four usable photo faces each, producing 820 sheet pairs. Eleven
sheets with missing partners or complex/foldout geometry are excluded from
scores; their mapping remains queryable.

`Ar`, `Av`, `Br`, `Bv` name two conjugate leaves and their two photo faces. Each
pair has a direct orientation and a whole-sheet reversal. It cannot independently
swap each leaf or choose its favorable face. The paired score retains the worst
face of the worse conjugate. Each leaf, photo face and top/outer/bottom edge has
its own score. Same-leaf recto-verso disagreement is an internal quality check:
it can expose draft errors, deformation or hidden binding width.

Raw scores use native camera pixels. Normalized scores apply one isotropic
height scale per photograph. Neither is universally calibrated millimetres.
Canonical shape transforms anchor to each photo's binding-entry axis; they are
not photographic registrations and cannot support contact overlays.

Rankings use provisional outlines. Similar rectangles are not distinctive cut
matches. Native reviews retain partial similarities, differences and holder
limits. `reviewed_only=True` on `ranked` means a native assessment exists,
including rejections; it does not mean a verified whole-sheet match. An
exploratory upper-cut ranking also retains straight-versus-tapered conjugate
patterns obscured by whole-outline distance. No comparison establishes
historical adjacency or a shared cutting event.

## Viewer and reproduction

Use **Bifolium cuts** in the existing Page edges tab's View selector. Options
selects sheets, conjugate leaf, photo face and whole-sheet orientation. Native
photos fit independently. The toolbar height is unchanged. Underlying leaves
use the existing layer controls.

`surfaces()` returns discrete native witness boxes with verified identity by
default. Its observations contain no cut points. The source hashes and exact
accepted patch list are bound to the native review; changing a box invalidates
that review. In f30v, separate f24v and f27v witnesses identify two visible
underlying leaves without asserting a complete inventory of the other layers.

Detailed results and sources are in the page_edges study folders
`visible_stack_20261112/` and `bifolium_cuts_20261112/`.
`publish_cut_studies.py` validates compact products against the atlas, writes
deterministic gzip toolkit copies and updates data-manifest hashes. Original
photos are read only. The research ridge queue is separate from reviewed cuts.
