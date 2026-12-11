# Foldout page and fold geometry

`manuscript/foldout_geometry.json.gz` exposes the four local photographs of the
f85/f86 rosettes sheet, the photographed outer envelope, named panel regions,
and approximate folds. The records use native pixels in their own photograph.
Every observation is bound to source SHA-256 and native dimensions.

```python
from vmsspatial import foldout_geometry, cut_profiles

geometry = foldout_geometry.load()
rosettes = geometry.photograph('1006231')
inside85 = geometry.page('f85v')  # only f85v1 and f85v2 panel regions
outside85 = geometry.page('f85r')  # observations of f85r1 and f85r2
panel = geometry.page('f86v4')
all_inside_panels = geometry.page('fRos')

profiles = cut_profiles.load()
photo_profile = profiles.profile('fRos')
```

`page()` returns one record per matching photograph. Its `panels` are limited
to the requested face, leaf or numbered panel, while `outer_contour_native`
and `folds` retain source context. A sheet alias such as `fRos` returns all its
panels. The outer context must not be mistaken for the selected panel's own
free-cut perimeter. The API does not flatten, reflect, stitch or reconstruct
an unphotographed physical sheet.

The sheet topology comes from the spatial toolkit's `resources/sheets.json`
entry `N:85-86`. Its original inside positions were placed on the quarter-size
photograph by eye to approximately 5 mm. Those rough locators proved inadequate
as displayed traces. The opened-sheet supplement now uses native photograph
review of curved crease centres and foreground paper lips, recorded in
`native_refinement.json`. Panel polygons use those curved paths too. Outside
captures still retain the toolkit scan estimates and their own provenance.
Approximate lines are never promoted to precise measurements by interpolation.

In the opened rosettes photograph, the first internal vertical division is a
crease above the horizontal fold and a binding entry below it. The external
left margin is not that binding entry. The second internal vertical division
and the horizontal division are creases, not cut edges. Each panel records
the roles of its boundary sides; its polygon is a region for locating that
panel and is not an independently cut leaf.

The existing cut-profile library retains one profile for each photograph or
component. `page_aliases` makes the rosettes and named panels discoverable
without duplicating them as fabricated leaf profiles. The source-native
supplement is attached as `foldout_geometry`; `foldout_geometry_ref` binds the
input. These profiles remain ineligible for ordinary cut rankings.
`normalization_basis='legacy_envelope_frame_not_binding'` explicitly marks
their existing normalized envelope coordinates: they are not a physical
binding frame. Native fold placement comes from the supplement. Use
`foldout_geometry.page()` when a named region, rather than its containing
photograph, is needed. A combined photograph is not counted as one physical
leaf, and its aliases do not fabricate complete reverse-face cut matches.
Physical-leaf records link relevant regions through `foldout_panel_observations`;
these references do not replace their independent `profile_ids` or change the
number of represented physical leaves.

The producer input is
`research/bifolium_drift_20261030/msi_parchment/page_edges/rosettes_review_20261115/geometry.json`.
The existing profile builder reads it when present, validates it against the
atlas and records its exact hash in `inputs`. Publishing the sidecar and its
manifest entry is separate from generating the native review. Validation
rejects stale sources, out-of-frame paths, open regions, cuts mislabeled as
folds, and attempts to promote panel regions into complete free-cut profiles.
The review producer runs `refine_inside.py`, `build_geometry.py`, then
`build_correction.py`. Native left-margin and foot traces distinguish the
foreground f85v1 lip from exposed underlying material; black-background
segmentation is used only on the exposed outer portions. Neither validation
nor passing software tests establishes physical-cut accuracy.
