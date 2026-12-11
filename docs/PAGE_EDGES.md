# Page edges and exposed leaf layers

For the inventory of revised masks, damage observations and closed-book leaf
surfaces, see the [toolkit and atlas integration plan](PHYSICAL_GEOMETRY_PLAN.md).

For the companion studies of visible margin stacks and paired conjugate-leaf
cuts, including separate APIs and evidence limits, see
[CUT_STUDIES.md](CUT_STUDIES.md). Existing `layers()` semantics are unchanged.

`vmsspatial.page_edges` reads a shared, source-specific atlas of page boundaries.
It keeps the identity of the photographed face separate from the leaf whose edge
is visible: a photograph of f38r can also contain an observation of f39r. A
boundary around the entire stack is not a boundary of the front leaf.

The atlas supplements `leaves.json.gz`; it does not silently replace the legacy
parchment scale, word registrations, page warp or downstream copy placements.
Review coverage and source provenance are part of the data, not an assumption
made by the reader. The initial imported boundaries are provisional; new reviews
can add precise, visible segments without claiming a complete hidden outline.
`reviewed` means a recorded visual inspection, potentially by an AI model. It does
not mean human certification or exact physical geometry. Consult each record's
`provenance`, uncertainty and visibility notes.

Sparse plausible anchors are not a verified continuous contour. In particular,
an almost straight gutter line can follow a shadow rather than the binding-entry
contour, and an outer line can include an exposed older leaf where the front
leaf curves inward. Old `cover_sequence_visual_sampling` records require a new
pixel-level review before their connecting spans can be treated as established
geometry. Being listed as reviewed in an older product does not resolve these
failure modes.

## Establish identity from the covers

The identification workflow starts at the cover views and advances through
successive captures: rectos from the back-cover end, versos from the front-cover
end. At each step, first identify the already established exposed layers; then
record the edge newly introduced by that leaf. This is a sequence reconstruction,
not independent boundary detection on each photograph. A strong image gradient
cannot establish which leaf it belongs to. Imported per-page outlines are only
baseline reference material and must not be promoted by their presence alone.

Keep the predecessor evidence, capture-to-capture registration, occlusions and
unresolved transitions with the new observation. If the cover or next capture
does not establish identity, record that gap rather than inventing a continuous
chain. Exterior head, tail and fore-edge views provide additional stack context;
they do not automatically identify individual leaves. This API preserves and
checks sequence references but does not itself establish the identities.

For a cut inside a visible stack, review both sides of the contour: the inward
side must be the foreground leaf, and the outward side must be the exposed older
surface or background. Ink exposed on that older surface is useful ownership
evidence; a candidate contour enclosing it as foreground must be rejected. Use
shared visible surface patches to check registration and brightness, rather than
assuming all margin features or all bright pixels refer to the same layer. A
second successor view can corroborate an older layer where it remains exposed.

The gutter side is part of this process. `edge: "fold"` denotes a visible
binding-entry/gutter landmark. Attempt to trace exposed segments there and keep
unresolved or concealed intervals explicit. It must not be interpreted as the
physical cut or full extent of parchment concealed in the binding.

## Read and select evidence

```python
from vmsspatial import page_edges

atlas = page_edges.load()  # data/manuscript/page_edges.json.gz
# Or: page_edges.load('/absolute/path/to/page_edges.json')
segments = atlas.edges('f39r', edge='outer')
all_candidates = atlas.edges('f39r', reviewed_only=False)
# Mark hypotheses are an explicit, separate query:
marks = atlas.edges('f39r', kind='overlap_mark')
```

`edges` returns copies of separate polylines, retaining each observation's
`source_id`. Limit the query to a photograph with `source_id=...`. The default
returns only reviewed `visible_edge` observations. `kind=None` includes stack,
mark and occluded-edge hypotheses. Do not join separate polylines across missing
intervals: those gaps may be a holding strip, hidden parchment, or uncertain
identity. Unknown source names raise an error; a valid face with no reviewed
segments returns an empty list.

## Complete modeled page footprints

Release 2026.11.11.7 supplies complete modeled perimeters for all 204 manuscript
photographs, representing 211 visible surfaces. Twenty-five complex photographs
use the component contract below. The five cover/flyleaf anchors and four
exterior views remain references. Coverage means a complete projected footprint,
not exact measurement of concealed cuts; most models remain provisional.
User counterexamples exposed wrong-layer and fitted-shape errors in release 6.
Only 36r, 37r, 41r, 77r and 82r have received the subsequent native neighbor-grain
correction. The other 199 remain unaudited at that stronger standard. Use the
opt-in eligibility contract below before assigning contact marks to a cut.

```python
models = atlas.outlines('f114r')
one_photo = atlas.outlines('f114r', source_id='yale:1006272')
reviewed_models = atlas.outlines('f114r', reviewed_only=True)
```

The optional `outline_models` table supplies a complete closed footprint and all
four sides for downstream displays and mask generation. `outlines` returns deep
copies, including provisional models by default. It is separate from `edges`:
a complete modeled ring can continue beneath a holding strip, while observations
keep unobserved intervals as gaps. Querying a complete model does not create or
promote any edge observations.

Each model has a unique `id`, identified `folio`, `source_id`, immediate
`predecessor_source_id`, `native_size: [width,height]`, `points_native` closed by
repeating its first point, and `edges` containing `top`, `bottom`, `outer`, and
`fold`. Each side has its own `points_native`, `status`, and explanatory `reason`.
The four side endpoints must meet at four corners, and their paths must constitute
exactly the ring at the export precision of 0.001 source pixel; path direction
and the first ring vertex may differ. Validation is linear in vertex count.

`uncertain_spans` on a side is an ordered list of `{start,end,reason}` records.
The zero-based indexes include both endpoint vertices and mark the intervening
modeled segments. A display should retain the complete path while distinguishing
those intervals, for example with a dashed line. An entire side may carry status
`occluded` or `modeled`. A `fold` remains the visible binding-entry landmark;
the closed footprint is not the full physical parchment cut hidden in binding.

An optional `uncertainty_bands_native: [{points, reason}, ...]` on a side contains
closed polygons in the same native source frame. Use every listed band. When
the list is absent or empty, fall back to legacy `uncertainty_band_native`;
do not draw or count that singular alias again when the plural list is populated.
Each band is a plausible range under
a holder, not a statistical confidence interval. Exclude this region from exact
cut or contact comparisons. The study exports `boundary_uncertainty_mask` and
`panel_boundary_uncertainty_mask` when a band exists; 255 marks uncertain pixels.
The separate `envelope_mask` and `panel_envelope` are modeled outer envelopes,
not material labels. Internal holes and holders remain independent exclusions.
Rejected outlines with `evidence.review_withdrawn` cannot enter the published
model table, even as provisional geometry.

Models use `status: "provisional"` or `"reviewed"` (`model_status` is also
accepted). Reviewed means that the model was inspected; it does not mean exact
geometry or that every interval is directly visible. `coverage` records
`modeled_perimeter_fraction: 1` separately from `visible_reviewed_fraction`,
which remains null when unmeasured. An uncertain or modeled interval prevents a
claim that visible reviewed coverage is 1. A full footprint is 100% modeled,
not 100% established physical-cut accuracy.

### Opt-in eligibility for contact-edge analysis

Full outlines are display drafts until individual physical-cut spans carry
explicit native evidence. A closed ring, `modeled_perimeter_fraction: 1`, an
inspected guide, or generic `status: "reviewed"` does not qualify a contour for
contact-mark assignment. The draft-generation methods can follow a nearby
contact line, painted boundary, holder edge or older leaf even when the shape
is smooth and the source hashes are correct.

```python
checks = atlas.outline_analysis_eligibility('f41r', source_id='yale:1006154')
for check in checks:
    for span in check['eligible_spans']:
        # Only this exact native span has the explicit review contract.
        use_for_candidate_contact_assignment(span['points_native'])
    print(check['whole_outline_eligible'], check['reasons'])
```

This opt-in query leaves `outlines()` and default displays unchanged. It returns
one result per requested surface, including `source_id`, `source_sha256`, model
and component IDs, `eligible_spans`, `review_results`, and explanatory `reasons`.
An optional `component_id` selects a single complex surface. A known component
folio selects that face; a catalog-label query examines the source's surfaces.
`whole_outline_eligible` requires every side segment to qualify. Binding entries,
hidden extents and image crops cannot qualify as free cuts. Historical contact
is never inferred: `historical_contact_established` remains false.

A separately inspected ordinary model or component can add
`contact_edge_reviews`, with records of this form:

```python
{
    'id': 'native-cut-review-id',
    'edge': 'outer', 'start': 12, 'end': 18,
    'status': 'verified',
    'basis': 'native_cross_surface_cut_verification',
    'source_sha256': current_source_sha256,
    'span_geometry_sha256': page_edges.outline_span_sha256(side_points[12:19]),
    'observation_id': 'reviewed-visible-contour-observation-id',
    'reason': 'Explain why this is a physical cut and identify both surfaces.',
    'evidence_refs': [
        {'source_id': current_id, 'source_sha256': current_source_sha256,
         'inspection_scale': 'native', 'reference': 'native review crop or evidence locator'},
        {'source_id': comparison_id, 'source_sha256': comparison_source_sha256,
         'inspection_scale': 'native', 'reference': 'native comparison crop or evidence locator'},
    ],
}
```

The referenced observation must use `visible_contour_v2`, be reviewed and
explicitly visible, name the same source/folio/side, and contain exactly the
reviewed span's ordered points. Its per-segment inside/outside checks must
document current material and an independently identified predecessor surface
or background across the cut. Here “across” means opposite sides of the boundary,
not automatically the recto and verso of the same leaf. Both that observation's
current and predecessor sources require native evidence references with matching
hashes. No resampling, nearest-curve association or geometry tolerance silently
transfers an approval to a changed draft.

Uncertain/occluded spans and intersections with holder uncertainty bands are
ineligible. Mixed-role sides can qualify only within their explicit free-cut
intervals. Unknown component ownership, stale geometry/source hashes, missing
native references, generic review status and unsupported observations all fail
the gate with reasons. Stale optional reviews do not prevent displaying the
underlying draft. Current full-outline records do not acquire these approvals
retroactively, including newly corrected native guides.

The query checks the declared evidence contract and its bindings; it cannot
certify that a reviewer interpreted the pixels correctly. Evidence references
are audit locators, not files fetched or visually inspected by this method.
Do not mechanically generate span checks or promote local texture correlation
to this contract. Eligibility establishes neither exact metric precision nor
historical adjacency, transfer direction, or writing order.

Foldouts and facing surfaces use a source-level `components` list. Each component
has its own unique `id`, closed `points_native` ring, four logical `edges`, status,
coverage and label. The source keeps the catalog text in `catalog_label` and
`folio`; this text does not establish a component's ownership. Identified faces
carry `ownership_status: "catalog_face_identified"` and an explicit component
`folio`. An unidentified connected surface has `folio: null` and
`ownership_status: "connected_visible_surface_catalog_group_only"`.
`outlines(folio)` finds identified component folios as well as source/catalog
labels, and returns the complete source container as a deep copy. It does not
assign an unknown component to a guessed folio. A multi-component source must
omit source-level `points_native` and `edges`; a singleton may retain identical
aliases. Displays must prefer components to avoid drawing those aliases twice.

Each complex source records `predecessors_by_sequence` and
`predecessor_sha256_by_sequence`. Every entry must name the actual immediately
preceding capture in its cover-anchored sequence and match the source hash.
All components remain in that photograph's native raster frame.

A logical side's `boundary_role` distinguishes `visible_cut_contour`,
`visible_binding_entry`, `image_crop`, `visible_folded_surface_limit`, and
`inferred_occluded_contour`. The last four do not establish a physical free cut.
A `mixed_surface_boundary` instead carries contiguous `role_spans` records
`{start,end,boundary_role,reason}` covering every intervening segment of the side.
These use the same inclusive vertex indexing as uncertainty spans. A crop closes
only the visible-surface model. `physical_perimeter_complete` must remain false
when closure includes crops, folds, binding or concealed limits.
`internal_fold_lines: [{points_native, role: "internal_fold_not_cut"}]` describe
creases inside a connected surface; they do not split it into separate leaves
or create extra perimeter cuts.

The predecessor must be adjacent in a sequence beginning at registered cover
anchors. Source hashes must match the current atlas, using top-level
`source_sha256` and `previous_source_sha256`, or `evidence.source_sha256` and
`evidence.predecessor_sha256`. Source dimensions, bounds and frame tags are
checked; a preview cannot substitute for native source coordinates. If present,
`sequence_id` must identify that same ordered step. The source image, registered
predecessor, difference image and method notes remain essential evidence; numeric
validation cannot decide which visible leaf owns a contour.

## Earlier leaves visible in later photographs

```python
visible_layers = atlas.layers(source_id='yale:1006272')  # photograph of f114r
f115_elsewhere = atlas.layers('f115r')                  # owning leaf identity
reviewed_identity = atlas.layers(verified_only=True)
tracking_states = atlas.layers(visible_only=False)
```

The optional `layer_observations` table keeps an earlier owning `folio` and
`origin_source_id` distinct from the later photograph's `source_id`. All returned
objects are copies. The default query includes only locally supported visible
evidence; it never draws a carried full outline. `kind: "exposed_surface"` has
matched native patch boxes and no physical cut geometry. A
`"visible_layer_edge"` additionally has `edge` and `points_native`, supported
by the current photograph's boundary contrast. A `"tracking_state"` has no
drawable points and records an occluded or unobserved layer.

`status`, `identity_status` and `visibility_status` are separate. Automatic
image matches remain provisional for all three. Recorded visual review may
mark identity and visibility `verified`; this is local evidence, not human
certification or a reconstructed historical page order. A negative match is
`unobserved`, not `occluded`. Positive reviewed occlusion requires an explicit
`reviewed_occlusion` basis. The tracker may report a foreground-overlap hint
without asserting that the older leaf has actually been identified underneath.

Every row carries current/origin source hashes and `lineage`: `sequence_id`,
ordered `source_ids`, `registration_ids`, parallel `transition_ids` (null where
no transition object exists), `registration_chain_complete`,
`cover_chain_complete`, and `local_identity_only`. Complete registration paths
cannot skip an adjacent capture or use a reversed transform. Missing transforms
reset active tracking; a later explicit local witness can still establish an
exposed surface without claiming a complete cover-derived identity chain.

Visible evidence requires `evidence.patches` containing `origin_box` and
`current_box`, with their reported NCC. A multi-step patch can also name an
intermediate `match_source_id`, `match_box`, and `match_source_sha256`; the
originating leaf identity remains unchanged. All boxes use their named source
rasters. For `automatic_local_texture`, validation requires NCC at least .92,
a nonadjacent local distractor margin of at least .06, reverse-match error at
most 2 preview pixels, holder exclusion, origin-foreground support and no
overlap with the current foreground model. These numeric checks validate the
reported evidence, not the image measurement itself.

A `reviewed_patch_witness` instead requires a nonempty `visual_review_basis`
and verified review states. A reported NCC below .92 additionally requires an
explicit `threshold_override_reason`. This preserves cases where a moving
transparent holder changes a recognizable numeral's appearance; it does not
silently relax the automatic threshold or invent a physical cut.

The study tracker reads existing first-pass labels only to veto holders and
uses the existing photograph strip detector. Labels do not prove leaf identity
and the old final clipped masks are not ground truth. Provisional page envelopes
also cannot veto contrary image evidence: strict older-texture matches inside
one are retained in the tracker's separate `ownership_contradictions` report.
They require ownership review before changing a page outline or adding a
visible label. No match or shared cut establishes historical adjacency.

Automatic named layers require `origin_ownership_basis: "inspected_outline"`
or `"reviewed_native_patch"`. A source photograph's folio label does not identify
every surface within its field of view: exposed older stack material may already
be present. The expanded research tracker uses 179 inspected ordinary models
and explicitly reviewed owned patches. Complex views do not seed guessed folio
identities. A patch-only review licenses that box,
not the rest of its source image. Uninspected automatic whole-page proposals
cannot seed named layers. Unowned persistent paper remains separate diagnostic
counterevidence without an owning folio.

The search attempts all four margin regions. Gutter matches remain surface-only,
because a binding-entry line does not establish a physical cut. An inspected
origin may propose a short physical-edge segment only outside its uncertain
contour intervals, with a matched owned patch and current-image contrast. A
reviewed surface box alone cannot authorize an edge. All automatically matched
surface and edge labels remain provisional.

Search also continues across registered captures that have no approved current
outline. A strict texture match there is retained in a `tracking_state` with
`visibility: "unobserved"`, `evidence.method: "automatic_surface_correspondence"`
and `candidate_patches`. It explicitly records `current_outline_available: false`
and `foreground_ownership_not_checked: true`. The same image-match and holder
checks apply, but exposure is unresolved: old ink can be transmitted through a
translucent foreground leaf. These candidates have no edge geometry and are
excluded from the default visible-layer query. Search counts distinguish actual
current-image searches from all photos referenced by the cover sequence.

The current shared release publishes six established reviewed surface witnesses
and one provisional short edge. The expanded scan's 122 additional visible
suggestions, 23 ownership conflicts and 3,512 unobserved states remain in the
study's `layer_work/full_ms_candidate_scan.json.gz`, outside this release's API
results. Native review found false matches even after the numeric gates passed,
as well as genuine foreground-outline errors. The archived scan predates those
secondary margin corrections and must not be treated as current identity truth.

## Coordinates and the schema

Version 1 uses these tables:

| Table | Required interpretation |
|---|---|
| `sources` | Object keyed by source ID. Each record has matching `id`, positive integer `width`, `height`, `frame: "image"`, `warp: "recorded"`; paths, hashes, image IDs, rotations and crop metadata supply provenance. |
| `observations` | `id`, `source_id`, `folio` (identified face or null), `edge`, `kind`, `status`, `points`, `uncertainty_px`, `provenance`. Additional visibility/review notes are retained. |
| `outline_models` | Optional complete modeled footprints: closed source-native ring, four joined sides, immediate cover-sequence predecessor and source hashes, review status and explicit uncertain spans. Kept separate from observations. |
| `layer_observations` | Optional image-supported attribution of an earlier owning folio in a later source: local patch evidence, optional visible edge segment, source hashes, ordered lineage, separate identity and visibility states. |
| `calibrations` | `id`, `source_id`, `kind: "ruler_projected"`, a 3-by-3 `matrix_px_to_mm`, `uncertainty_mm` (null when unquantified), and ruler provenance. |
| `registrations` | `id`, `from_source_id`, `to_source_id`, 3-by-3 `matrix`, `status`, and correspondence/quality evidence. |
| `overlaps` | Evidence records linking observed contacts or candidate mark origins; these are not inferred from cut similarity. |
| `sequences` | Object keyed by sequence ID: each has `direction`, `anchor_source_ids`, and ordered `source_ids`, all referring to registered sources. Inspection sequence is not a reconstructed historical order. |
| `transitions` | Optional list: `id`, `sequence_id`, nonnegative integer `step`, `from_source_id`, `to_source_id`, `status` (`reviewed`, `provisional`, `unresolved`), `registration_id` (ID or null), `observation_ids`, and reason/evidence. |

Every point is `[x,y]` in the full, explicitly named source image, x right and y
down. Image boundary coordinates may equal width or height. If a source is an
upright MSI derivative, its rotation from the raw capture belongs in the source
record. A thumbnail's dimensions do not change the coordinates of an observation;
the viewer scales from the registered source dimensions to the displayed image.
Changing crop, rotation or resolution requires a named transform or a new source.

Edges are `top`, `bottom`, `outer`, `fold`, or `mark`. Kinds are `visible_edge`,
`occluded_edge`, `overlap_mark`, or `stack_edge`. Status is `reviewed` or
`provisional`. `folio` names the leaf face that owns the observation, rather than
automatically taking the photographed front face. An unknown stack layer keeps
`folio: null`. IDs are unique across observations, calibrations and registrations.

An observation may link `sequence_id`, `transition_id`,
`predecessor_observation_id`, or `predecessor_observation_ids`, either directly or
inside `provenance`. The validator checks these references and refuses a
self-predecessor. Transition registration references must match the stated
source-to-destination direction. The transition's reason and visual evidence
remain essential: passing validation does not certify the reconstruction.

## Explicit contour review contract

Newly corrected contours can opt into `review_contract: "visible_contour_v2"`.
This supplements schema version 1 without changing the frozen MSI audit. For a
reviewed record under this contract, the validator requires:

- `visibility: "visible"` and a visible-edge or stack-edge kind.
- `boundary_role: "visible_cut_contour"` for top, bottom and outer contours;
  `boundary_role: "visible_binding_entry"` and `concealed_extent_known: false`
  for a fold/gutter observation.
- `ownership_evidence.predecessor_source_id` identifying another known source,
  plus a nonempty `basis` explaining the observed ownership evidence.
- `ownership_evidence.outside_surface`: `identified_predecessor`,
  `unidentified_underleaf`, `background`, `binding`, or `facing_leaf`. At the
  gutter only `binding` or `facing_leaf` is accepted; the facing leaf must not be
  assumed to be the predecessor photograph's foreground leaf.
- `ownership_evidence.span_checks`: one check for every consecutive pair of
  contour points. Each has a zero-based `segment_index`, `inside_point`, and
  `outside_point`. Both check points must be in the current source frame, lie on
  opposite sides of that contour segment, and project onto that segment.

These checks require evidence for the interpolated spans, not just the endpoints.
They must be selected by inspecting the actual surface on each side. Generating
offset check points mechanically would satisfy their geometry while providing
no image evidence; it is not a valid visual review. Passing the validator checks
structure, coordinate consistency and the declared interpretation, not whether
the pixels substantiate that interpretation. A source preview, every check point,
and the drawn connecting span still need visual review. A doubtful span remains
provisional or is omitted as an explicit gap.

All contour and span-check coordinates use the same current source raster. When
importing a review made on a smaller preview, transform `inside_point` and
`outside_point` using exactly the same resize/crop mapping as the contour itself.
Do not confuse a review tolerance with a measured uncertainty or replace missing
ownership evidence by densely interpolating a sparse line.

An outer contour may additionally record
`ownership_evidence.matched_exposed_patch`: matching `previous_source_id` and
`current_source_id`, their `previous_source_sha256` and `current_source_sha256`,
native `previous_box` and `current_box` rectangles, and a finite `ncc` score in
`[0.85, 1]`. The sources must match the observation and its stated predecessor,
and both hashes must match the current bundle. The outer contour must be
strictly monotone in y and cover the entire current patch height. Validation
recomputes clearance over all contour vertices and the patch-height endpoints;
the entire matched patch must lie outside the foreground contour, on the right
for a recto and left for a verso. A stored clearance number is never trusted.

This witness can reject a contour that wrongly encloses a matched older-leaf
mark, even if the contour has plausible span-check metadata. The NCC value is
still a reported image measurement, not recomputed by this numeric validator;
its image evidence and matching method remain reviewable provenance. A patch
match establishes local appearance correspondence, not historical adjacency.

`page_edges.validate(bundle)` checks required source tags, dimensions, IDs,
references, finite in-bounds points, nonnegative stated uncertainties, allowed
types and nonsingular matrices. It raises `EdgeDataError` with the offending
record. It does not certify the content of an overlap hypothesis or its physical
interpretation.

The edge atlas's `image` frame is deliberately distinct from the existing
`vmsspatial.frames` word-coordinate tags. Do not pass it as if it were a
`recorded` XML-frame or `flat` word table. Use a registered transform before
combining coordinates, and retain its uncertainty and photographic warp limits.

## Ruler-based projected measurements

```python
measured = atlas.projected_mm(observation_id, calibration_id=calibration_id)
points_mm = measured['points']
```

Only a calibration belonging to that observation's source is accepted. Without
an explicit calibration ID, there must be exactly one for the source. There is
no fallback to catalogue height, DPI metadata or a ruler on a different image.
The result carries `frame: "ruler_plane_mm"`, `units: "projected_mm"`, the
calibration record, and `surface_distance: False`.

A photographed ruler measures projected distances in its plane. It does not
recover the hidden gutter, flatten a curved leaf, or give true surface distances.
Null uncertainty means unquantified, not zero. A projective transform may have
direction-dependent scale; keep the matrix instead of replacing it with one
pixels-per-mm number. See [the MSI audit](MSI_LEAF_AUDIT.md).

## Transfer to another photograph

```python
candidate = atlas.map_to_source(observation_id, registration_id)
# Low-level, explicit transform (no source identity checks):
xy = page_edges.transform_points(points, matrix)
```

The registered operation checks the transform's direction and source identity.
It returns a provisional candidate with `visibility: "unreviewed_after_transfer"`
and keeps the original observation and registration IDs. It clears the pixel
uncertainty instead of inventing a propagated error estimate. An out-of-frame
transfer raises an error; it is never silently clipped. The low-level operation
rejects singular/nonfinite matrices and points or segments crossing projective
poles. Registration transfers coordinates; it does not establish that an edge is
visible, identifies the same leaf, or is correctly mapped on nonplanar parchment.

Transfers retain a v2 source review under `provenance.source_review`, removing
its top-level contract and ownership checks from the destination observation.
Those check points belong to the original photograph. They must not be presented
as destination-frame evidence or used to promote a transferred line without a
new destination-image review.

## Carry an established layer through the sequence

```python
candidate_layer = atlas.carry_forward(
    observation_id=reviewed_cover_edge_id,
    sequence_id='r',
    to_source_id=next_recto_source,
)
```

This operation starts from a reviewed `visible_edge` or `stack_edge` observation.
A cover-anchored stack edge may have `folio: null`; preserving it does not give it
a leaf number. The method traverses the exact concatenation of
`anchor_source_ids` and `source_ids`, composing every adjacent transform. Each
transition must have its matching zero-based step and registered direction. It
refuses backward movement, duplicate sequence sources, skipped or ambiguous
transitions, unresolved transitions, and absent registrations. It also refuses
geometry outside an intermediate image rather than silently clipping it.

Provisional registrations may carry a reviewed seed forward as a hypothesis.
The result is always `status: "provisional"`, `visibility: "unknown"`, and
`identity_chain_verified: false`. The composed matrix, ordered transition and
registration IDs, and original observation provenance are retained. Unknown
pixel uncertainty remains null. A provisional pairwise boundary cannot serve as
a seed. Thus a sequence with unresolved cover transitions cannot produce a
cover-established lineage, even if later isolated pairs register well.

## Compare cuts without assuming contact

```python
a = atlas.edges('f39r', source_id=source_a, edge='outer')
b = atlas.edges('f39v', source_id=source_b, edge='outer')
score = page_edges.compare_profiles(
    a, b,
    bounds_a=[ax0, ay0, ax1, ay1],
    bounds_b=[bx0, by0, bx1, by1],
    mirror_b=True,
    min_coverage=0.5,
)
```

Bounds must be explicit, independently chosen extents in the two source frames;
prefer reviewed leaf extents. The profile follows normalized x for top/bottom,
normalized y for outer/fold. The cross-edge displacement is divided by bounds
height or width respectively. The comparison therefore measures relative shape
and discards absolute size. It removes translation and linear tilt on the common
observed support. It does not remove nonlinear page curvature or perspective.

The two sets must each identify one folio, source, and anatomical edge. Each
polyline must be monotone along that edge. Separate intervals remain separate;
the code does not extrapolate or bridge missing support. Overlapping traces must
be reconciled first. Opposite faces require explicit `mirror_b=True` (horizontal
reflection). The default rejects provisional, occluded and mark records and
requires 50% common sampled coverage. `allow_provisional=True` is an explicit
exploratory mode and is recorded in the result.

The result includes RMS shape difference, maximum difference, correlation (null
for straight profiles), coverage, compared sample positions and residuals. Small
RMS is a candidate cut resemblance. It is not evidence by itself of former
adjacency, manufacturing together, common damage, or a particular writing order.
Historical overlap claims need separate mark morphology, image identity,
registration and alternative explanations. Scores carry
`historical_contact_established: False` to prevent accidental promotion.
