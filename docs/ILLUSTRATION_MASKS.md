# Herbal illustration masks

The [Illustrations tab](https://eo777.github.io/vms-spatial/viewer/illustrations.html) uses the portable catalogue in `data/manuscript/illustration_masks/index.json`. It covers 125 physical faces and 129 Herbal panels, including foldouts. The current catalogue contains 39 earlier masks, the corrected f4r and 89 screened additions.

All 129 cards appear in manuscript page order by default. [Golf order](https://eo777.github.io/vms-spatial/viewer/illustrations.html#order=golf) follows the atlas’s Golf 2.1 Path 1 sequence of bifolia, preserving the pages within each bifolium. Both sequences are stored in the catalogue’s `orders` field. Card previews fit the available space. Select a card for the full cutout and individual mask, outline and transparent image downloads.

Choose **Compare** for the original photograph orientation at a common nominal physical scale. Enter folios separated by spaces, one comparison row per line, or select cards to add to the last row. Select **Show** to update the image and link. Sorting the cards keeps comparison rows intact. Export a JPEG below 980,000 bytes or save the layout as JSON. The presets and saved row links follow the local Parchment tools app.

## Atlas masks

Choose [Classifier mask](https://eo777.github.io/vms-spatial/viewer/#colors=classifier) or [Stain mask](https://eo777.github.io/vms-spatial/viewer/#colors=stain) under **View**. Both replace the word boxes in the existing page frame. **How to read the measures** contains the colour key. Select an image to download its indexed PNG.

The 231 classified panel faces map to 224 atlas pages. The RGB classifier estimates ink, paint, parchment and other material classes. Its transfer and show-through labels are candidates. Stain maps show the separately estimated stained area and gradual or sharp tide lines on 204 atlas pages. The original study measured 197 first panels. These maps use the saved panel frame, with versos reflected back to photograph orientation. The two f101 panels share a frame with a divider, and hatching indicates the unassessed outer panel in the stain view. Missing maps are marked in place.

### Rosettes

The seven additional atlas pages are f85r1, f85r2, f86v3 through f86v6 and the unfolded inside, [fRos classifier](https://eo777.github.io/vms-spatial/viewer/#colors=classifier&expanded=fRos) and [fRos stains](https://eo777.github.io/vms-spatial/viewer/#colors=stain&expanded=fRos). The classifier reads each of the twelve faces in the study’s panel frame, using the original photographs, mapped word rectangles and opposite side. The upper row unfolds vertically and the lower row turns horizontally. The reverse registration found few matches. Show-through and material near creases are particularly uncertain. The pass assumes no closed-book neighbour.

The six inside classifications are projected back onto the unfolded photograph. The stain watershed runs once per photograph, including across internal folds. Shadows and creases can resemble staining. Each page record identifies the capture and its half-open native pixel bounds. Classifier pixels sample every second native pixel and stain pixels every fourth, starting at the upper left of those bounds. Each panel records its native-to-classifier transform.

The palette indices, panel IDs and source checksums are recorded in `data/manuscript/atlas_masks/index.json`. Classifier PNG indices preserve the final material codes. The stain display uses the study’s stained region, tide-line scores and outline. Its boundary colours take precedence over the area fill.

### Rebuild

Run `python publish/import_masks.py --study <msi_parchment>` from the toolkit to refresh both catalogues from the saved study products. The importer checks the artwork, generates small card previews and derives both orders from the atlas layout. The publisher verifies and includes only files referenced by the active indices.

After changing any Rosettes envelope, panel geometry, word boxes or photograph registration, run `python publish/import_masks.py --rebuild-rosettes --study <msi_parchment>`. This refreshes the twelve panel faces together before importing both catalogues. It needs the trusted research checkout with its original RGB scripts, fitted model, Python dependencies and the four photographs listed in `page_edges/atlas.json`. The public release contains the finished masks and adapter. Viewing and downloading the results requires no study files. Updating the other classifier or artwork masks requires regenerating their original study products before importing.

## Python

Install the toolkit's `images` extra for image operations. The library discovers the research catalogue in the original workspace and the portable catalogue in a standalone clone. To choose another copy, pass its directory or set `VMS_ILLUSTRATION_MASKS`. To regenerate cutouts from the portable catalogue, supply `source_root` containing the named photographs with the recorded checksums.

```python
from vmsspatial.illustration_masks import IllustrationLibrary

lib = IllustrationLibrary()
mask = lib.mask('f5r')                  # Boolean raster, original saved resolution
record = lib.record('f5r')              # Source identity, hashes and 3×3 transforms
contours = lib.outlines('f5r')          # Outer boundaries, holes, disconnected strokes
source_xy = lib.to_source('f5r', [[100, 200]])
hit = lib.contains_source_points('f5r', source_xy, warp='recorded')

lib.export_comparison(
    [['f4r', 'f4v', 'f5r', 'f5v'], ['f20r', 'f20v', 'f21r', 'f21v']],
    'herbal_comparison.jpg',
)
lib.regenerate_cutout('f5r').save('f5r.png')
```

```text
python -m vmsspatial.illustration_masks list
python -m vmsspatial.illustration_masks compare --rows "f5r f21r; f5v f21v" --out comparison.jpg
python -m vmsspatial.illustration_masks regenerate f5r --out f5r.png
```

`expand('f90v')` returns the separate panel IDs in the inventory's order. To sample or measure a foldout, select one explicit ID, e.g. `f90v1`; no stitching is inferred. Export metadata retains expanded rows, placement rectangles, common scale, catalogue hash, image checksum and any final size reduction.

## Coordinates and semantics

- `mask.source_to_mask` maps the named original photograph's pixel centres to the mask raster. Invert it for source coordinates. x increases right, y down. Verso masks can be reflected; never assume their orientation from the filename.
- `outlines/*.json.gz` contains contour hierarchy, hole flags, mask coordinates and source coordinates. Contours approximate occupied drawing/paint pixels at 0.35 mask-pixel tolerance. They are **not filled botanical silhouettes**, semantic leaves, botanical species labels or complete reconstructed drawings.
- `metrics.mask_pixel_area` is exact. Source area is approximate: the projective area Jacobian is integrated at occupied pixel centres. The source centroid uses those weights. Bounding boxes and component counts are also retained.
- `cutout.source_to_display` and `bbox_in_display` register the trimmed transparent PNG. Its retained RGB values come from the source photograph. The display uses an inherited nominal native scale of 15.84 pixels/mm, not a new ruler calibration or correction for perspective and page warp.
- These are **recorded photograph** coordinates. The text toolkit normally uses a flattened frame; transform text back through its explicit registration/warp before comparing. `contains_source_points` rejects `warp='flat'`.
- `reviewed_legacy` means the existing saved mask was preserved, not that every pixel is ground truth. `screened_envelope` means original and cutout were visually compared and selection corrections saved; it does not mean a pixel-by-pixel hand tracing. Pale stems, brown roots, text touching artwork and edge remnants can still require local review. Consult the source/cutout sheets before fine shape or area conclusions.

## Research workspace files and regeneration

The complete study catalogue and review history live under `research/bifolium_drift_20261030/msi_parchment/illustration_masks/` in the research workspace. The following paths refer to that directory.

`masks/` is authoritative; `cutouts/` is the ready-to-use derivative; `outlines/` is compressed spatial data. `index.json` records hashes, source paths, classifier provenance, construction and prior comparison recipes. `browser.json` is a compact derivative. `reviews/` contains the source/cutout pairs for the new panels. `verification.json` records exact regeneration and transform checks.

Regenerating a cutout requires the source photograph at its recorded path (or a supplied `source_root` for relative paths), but making comparisons or using masks/outlines requires only this catalogue directory. Original photographs and model arrays are not duplicated. SHA-256 checks fail explicitly if an asset or photograph changes.

The builder `msi_parchment/build_illustration_masks.py` can reconstruct the collection from the earlier masks and existing classifier products. Its frozen `review_edits.json` uses canonical mask coordinates. The one-time thumbnail selection scripts refuse to reinterpret edits after review crops change. Do not rerun them against a later index. For new corrections, transform the inspected source polygons to canonical coordinates and update the frozen edits; preserve original reviewed masks unless deliberately versioning a correction.

Re-run `illustration_masks/verify_library.py` after changing the library. The small toolkit tests cover mirrored/projective frames, holes, invalid coordinates, checksums, foldout expansion and scale-preserving comparisons.

Some local corrections also use `review_edits.json` entries named `raster_additions`: frozen binary masks in the panel's canonical mask frame, with their own checksum, source-photo checksum and explicit source-to-mask transform. The builder validates those before merging them. The f48r/v pale-drawing corrections retain their source-region definitions and method in `f48_recovery/manifest.json`.

`reviewed_revision` identifies an explicitly corrected earlier mask. For f4r, `prior_versions/f4r/initial/` preserves its original mask, cutout, contours and catalogue record. The current revision uses a new canonical raster, so use its current transforms rather than reusing prior mask coordinates. Verification checks the preserved original checksum separately from the corrected current mask. The catalogue now contains 39 unchanged earlier masks, one revised earlier mask, and 89 screened additions; all 40 original earlier versions remain preserved.

That f4r archive is also a standalone one-panel catalogue: pass `prior_versions/f4r/initial/` to `IllustrationLibrary` to load or regenerate the initial version with the same API. Its original cutout was verified to regenerate exactly.
