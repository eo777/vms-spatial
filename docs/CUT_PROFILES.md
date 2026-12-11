# Page cut profiles

The shared `manuscript/cut_profiles.json.gz` product is organized around the
page whose cut is being studied. It contains a profile for every manuscript
photograph, with separate components for combined or folded views, and a
physical-leaf index linking recto, verso and alternate photographs. It is used
by **Page profiles** in the existing regional-sampling **Page edges** tab.

Full outline paths remain drafts. Independently detected own-page cut spans
are attached separately in their native source frame. The library does not
turn an unobserved stretch into an exact edge by connecting its endpoints.
Automatic spans are provisional; an algorithmic search radius is not a
measured physical error bound. The binding entry is displayed separately from
the three free cuts and is excluded from cut-similarity scores.

Named foldout or combined-view components with three explicit visible free
cuts and a binding entry can be compared as photographed. Their presentation
warning remains attached; they are not flattened metric sheets. Folded
surface limits, image crops and unidentified combined components are not
ranked as complete free-cut profiles. Uncertainty remains metadata for shape
discovery. The separate confidence-filtered comparison excludes recorded
uncertain intervals unless an independent observed span supports them.

```python
from vmsspatial import cut_profiles

library = cut_profiles.load()
leaf = library.leaf('f37')             # all photographs of this physical leaf
recto = library.profile('f37r')        # source-specific profile
candidates = library.ranked('f5v', edge='outer', basis='shape', limit=12)
comparison = library.compare('f5v', 'f22v', edge='outer', basis='shape')
filtered = library.ranked('f5v', edge='outer', basis='confidence')
observed_only = library.ranked('f37r', edge='outer', supported_only=True)
sheets = library.paired_sheets('f37r', edge='outer', basis='shape', limit=10)
```

Use a profile ID when a folio has several photographs. `profiles(folio)`
returns all matching records. `leaf()` retains both faces rather than
averaging away a real disagreement caused by curl, reference geometry or a
misplaced trace. A representative photo is selected by observed support;
that selection does not establish a complete reconstructed physical cut.

Each profile records source SHA-256, native dimensions, source geometry hash,
the original model reference and the native-to-profile matrix. The frame is
defined independently for each page: its own binding-entry top is the origin,
its own binding-entry axis is vertical and its outer edge is on the positive
horizontal side. One isotropic scale sets binding-entry height to 1000.
There is no pair-fitted affine/elastic transform. These coordinates must not
be used to project a proposed page onto a photograph of another page.

Whole-cut comparisons report the mean boundary RMS across top, outer and
bottom. Edge comparisons separately report chord residual RMS, local maximum
and 95th-percentile mismatch, chord-angle difference and local tangent
disagreement. Local mismatches contribute to ranking so a short bevel or
notch is not hidden by a long straight portion. The `distinctive` field only
indicates curvature in both curves; it does **not** establish a rare match.
Read any attached native review before interpreting a nomination.

`paired_sheets()` compares both conjugates and both reverse faces using the
new profiles where a complete, unambiguous set of four eligible views exists.
It allows the two conjugates to have different cuts, but they
must match the corresponding two cuts on the candidate sheet under one
consistent sheet orientation. The worst of the four face scores determines
the paired score. A close match on one side cannot conceal a poor other side.

The viewer defaults to **Complete profile shape** (`shape_rankings`), which
uses the entire stored profile to retrieve candidates, including uncertain
draft sections. It reports the uncertain sample count and common confident
extent without promoting the draft to an observed cut. Previously recorded
native cut findings and guides are retained on their corresponding profiles.

**Confidence-filtered sections** (`rankings`) remains a separate comparison.
The Python API defaults to `basis='confidence'` for backward compatibility;
choose `basis='shape'` explicitly for discovery. Both modes use observed
samples where available and draft samples elsewhere. Confidence-filtered
comparison needs at least 40 samples and 25% common usable extent after
uncertainty exclusions. No filtered candidates means insufficient usable
confidence data, not that a page has no shape matches.
The viewer displays the complete stored draft, with lighter dashes over
uncertain intervals. Those coordinates have not disappeared from the library;
displaying them does not add them to the confidence-filtered score. The used extent is reported
beside each saved score. This distinguishes uncertain placement from missing
geometry and preserves the full cut shape for inspection.
`supported_only=True` instead ranks the jointly observed intervals, requiring
at least 40 samples and 25% of the compared edge. It retains gaps and refuses
conflicting support. Those spans can still be automatic, provisional
measurements. A low score is neither proof of an identical cut nor evidence
of manuscript order. Recto-verso disagreement is retained as a review flag.

Normalized shape is separate from physical size. Available MSI/ruler
measurements remain in the existing page-edge calibration API; their scale
must not be applied to other photographs without an independently measured
registration. The closed fore-edge, head and tail reviews are recorded as
external shape constraints, without assigning arbitrary folio numbers to
closed-book stripes.

Rebuild and publish from the workspace root:

```powershell
python research/bifolium_drift_20261030/msi_parchment/page_edges/page_profiles_20261112/build_profiles.py --additional-observed research/bifolium_drift_20261030/msi_parchment/page_edges/full_margin_coverage_20261112/edge_tracking/black_boundaries_filtered.json.gz --additional-review research/bifolium_drift_20261030/msi_parchment/page_edges/page_profiles_20261112/taper_review/native_pair_reviews.json --publish
```

Additional independent own-cut measurements can be supplied with repeatable
`--additional-observed PATH` arguments. The published manifest records the
exact inputs, including the separate black-background boundary pass when used.

The publisher validates source frames, isotropic transforms and evidence
references, writes a deterministic compact gzip and updates the toolkit data
manifest. The full native cut detector is a separate source-evidence stage;
rebuilding the library does not silently rerun or replace it.

Native corrections are shared through `page_edges.json.gz` and this profile
product, with regenerated source/panel masks. Each profile's
`model_geometry_sha256` identifies the current source geometry; consumers
must invalidate their own cached derived comparisons when it changes.
The producer reads the source-bound `native_outline_corrections.json` registry.
Its `support_exclusions` withdraw rejected holder, older-leaf or misplaced
segments from both comparison bases. Merely replacing a draft is insufficient:
otherwise an old automatic span could override the corrected curve.

`profile['withheld_support']` retains each withdrawn ID, reason, native source
hash, review reference and original evidence reference. The original detector
products remain historical diagnostics; they are not the corrected profile
library. Missing IDs, changed source hashes or changed review inputs fail the
build. Use `supported_spans` from the current profile for active support.
