# Herbal illustration masks

The reusable catalogue is at `research/bifolium_drift_20261030/msi_parchment/illustration_masks/index.json` in the Voynich workspace. It covers all 125 physical faces / 129 panels in `herbal_inventory.json` (the Herbal inventory, including foldouts). Forty masks from the earlier illustration comparisons are preserved byte-for-byte; 89 additional panels have classifier masks with visually screened artwork selections.

The existing Parchment tools app has an **Illustrations** tab at `msi_parchment/regional_sampling/illustrations.html`. Enter folios separated by spaces, one comparison row per line. It preserves original handedness and common nominal physical scale. It exports a JPEG below 980,000 bytes and a reusable layout JSON. The hash URL also saves the rows. The catalogue browser downloads masks, outlines and transparent cutouts individually.

## Python

Install the toolkit's `images` extra for image operations. The catalogue is discovered inside this workspace; in a separate checkout, pass its directory or set `VMS_ILLUSTRATION_MASKS`. The saved library can be consumed without the temporary classifier cache.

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

## Files and regeneration

`masks/` is authoritative; `cutouts/` is the ready-to-use derivative; `outlines/` is compressed spatial data. `index.json` records hashes, source paths, classifier provenance, construction and prior comparison recipes. `browser.json` is a compact derivative. `reviews/` contains the source/cutout pairs for the new panels. `verification.json` records exact regeneration and transform checks.

Regenerating a cutout requires the source photograph at its recorded path (or a supplied `source_root` for relative paths), but making comparisons or using masks/outlines requires only this catalogue directory. Original photographs and model arrays are not duplicated. SHA-256 checks fail explicitly if an asset or photograph changes.

The builder `msi_parchment/build_illustration_masks.py` can reconstruct the collection from the earlier masks and existing classifier products. Its frozen `review_edits.json` uses canonical mask coordinates. The one-time thumbnail selection scripts refuse to reinterpret edits after review crops change. Do not rerun them against a later index. For new corrections, transform the inspected source polygons to canonical coordinates and update the frozen edits; preserve original reviewed masks unless deliberately versioning a correction.

Re-run `illustration_masks/verify_library.py` after changing the library. The small toolkit tests cover mirrored/projective frames, holes, invalid coordinates, checksums, foldout expansion and scale-preserving comparisons.

Some local corrections also use `review_edits.json` entries named `raster_additions`: frozen binary masks in the panel's canonical mask frame, with their own checksum, source-photo checksum and explicit source-to-mask transform. The builder validates those before merging them. The f48r/v pale-drawing corrections retain their source-region definitions and method in `f48_recovery/manifest.json`.

`reviewed_revision` identifies an explicitly corrected earlier mask. For f4r, `prior_versions/f4r/initial/` preserves its original mask, cutout, contours and catalogue record. The current revision uses a new canonical raster, so use its current transforms rather than reusing prior mask coordinates. Verification checks the preserved original checksum separately from the corrected current mask. The catalogue now contains 39 unchanged earlier masks, one revised earlier mask, and 89 screened additions; all 40 original earlier versions remain preserved.

That f4r archive is also a standalone one-panel catalogue: pass `prior_versions/f4r/initial/` to `IllustrationLibrary` to load or regenerate the initial version with the same API. Its original cutout was verified to regenerate exactly.
