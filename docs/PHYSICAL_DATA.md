# Page edges, damage observations and closed-book relief

The [Edges tab](https://eo777.github.io/vms-spatial/viewer/edges.html) shows the closed book from three sides. The [exterior mask guide](EDGE_STACK.md) explains how to retrieve the individual pixel assignments for leaves, folds, quires, bifolia, exposed surfaces and voids.

In the atlas **View** menu, choose **Warp height** or **Warp difference**. The map takes the place of the word boxes in each folio’s frame. Both views keep the full page order. Where a grid or predecessor is unavailable, the frame gives the reason. Expand a page for a larger map, or select the map to download its PNG. **How to read the measures** contains the colour key and original study figure. [Absolute height on f5r](https://eo777.github.io/vms-spatial/viewer/#colors=warp&expanded=f5r) · [Difference on f5r](https://eo777.github.io/vms-spatial/viewer/#colors=warp-diff&expanded=f5r)

Absolute height is signed displacement from the modeled reference plane. The difference is the current height minus the previous physical leaf’s height at matching millimetres from the head and fold. The exterior tracing supplies the leaf order, including f11 → f13 and f58 → f65. Both faces of a leaf use the same model. Hatching identifies areas outside the shared sampled extent. The first leaf has no predecessor. Both maps use blue toward the front cover and red toward the back, saturating at ±6 mm, with contours every 0.5 mm between −3 and +3 mm. The maps interpolate the released height grids. The original JPG preserves the study figure.

The capture selector identifies the Yale photograph. The download links provide the native envelope PNG and the leaf’s grid and edge curves. Pan or zoom the native photograph independently. Edge and damage overlays share one photograph. Choosing the 3D relief replaces it. [Edges and damage on f5r](https://eo777.github.io/vms-spatial/viewer/#expanded=f5r&physical=edges,damage) · [3D relief on f5r](https://eo777.github.io/vms-spatial/viewer/#expanded=f5r&physical=relief)

| Layer | What the release contains | Example |
| --- | --- | --- |
| Page edges | 204 photographs, 211 surfaces and 738 references to native, panel and uncertainty masks. Solid and dotted green indicate reviewed and provisional span support. A modeled perimeter can include a fold, crop or concealed boundary. | [Rosettes, panel f85v1](https://eo777.github.io/vms-spatial/viewer/#expanded=fRos&panel=f85v1&physical=edges) |
| Damage observations | 118 lower-region assessments, including 15 clear, 19 possible and 84 with no established crease. The capture records also include head and fore-edge features, wrinkle locators and samples, and margin marks. Each record states its source, status and geometry. A face-level assessment has no drawable position. | [f32v wrinkle samples](https://eo777.github.io/vms-spatial/viewer/#expanded=f32v&physical=edges,damage) · [f20r darkening assessment](https://eo777.github.io/vms-spatial/viewer/#expanded=f20r&physical=damage) |
| Closed-book relief | 59 leaves in quires 1–8. Each has head, tail and fore-edge curves with visible-gap flags, an inferred fold and a signed height grid at 4 mm spacing. Recto and verso refer to the same leaf grid. | [f5v relief](https://eo777.github.io/vms-spatial/viewer/#expanded=f5v&physical=relief) |

The physical overlay uses Yale native pixels. Recorded word boxes can be projected onto that photograph where the registration matches its image ID and dimensions. The inspector reports its residual. The text atlas retains its own Recorded/Flat setting. The 3D view uses a closed-leaf millimetre frame. Source photos load from Yale on request. The geometry, observations, uncertainty masks and model also work offline from a clone served over localhost. [Page without a matching text registration](https://eo777.github.io/vms-spatial/viewer/#expanded=f116v&physical=edges,relief)

## Read the release

Install from a clone with `python -m pip install -e .`. For rebuilding native masks and surfaces use `python -m pip install -e ".[images]"`. From the checkout, `python -m http.server 8000` serves the atlas at `http://localhost:8000/viewer/`.

```python
from vmsspatial import page_edges, physical

data = physical.load()
mask = data.mask("f5r")                          # verified PNG path, source, size and component
band = data.mask("f5r", role="boundary_uncertainty_mask")
panel = data.mask("f5r", role="panel_envelope")  # includes matrix_source_to_panel
marks = data.observations("f5r")                 # a list, empty for missing coverage
surface = data.surface("f5")                     # warp_mm[head_to_tail][fold_to_fore]
outline = page_edges.load().outlines("f5r")
```

Use `data.captures(folio)` to list matching captures, and supply `source_id` and `component_id` to select an ambiguous mask. Capture objects carry the source identity and SHA-256, panel transforms, side status and review provenance. `data.index['exterior']` points to the saved native traces with their original assignments and gap information. `physical.read_object(data.root, ref)` verifies and reads an object. `vmsspatial verify-data` verifies all reachable assets.

## Replace one envelope

Use an 8-bit PNG in the exact native photograph dimensions, with values 0 and 255 and a single connected component. Start with the downloaded component mask. A panel mask or a multi-component photograph’s union has a different meaning.

```sh
vmsspatial physical-data plan  --folio f5r --mask revised-f5r.png
vmsspatial physical-data build --folio f5r --mask revised-f5r.png --out staging/physical
vmsspatial physical-data check --out staging/physical
```

The first command lists affected captures, profiles, contact reviews and surfaces. Read the candidate with `physical.load("staging/physical")`. Both `page_edges.load(physical_data=candidate)` and `cut_profiles.load(physical_data=candidate)` accept that object. To make it the default in this checkout, run the same build against the original base without `--out`. Reload the atlas. The release publisher picks up the active index and every referenced object. To revise an already staged collection, use `--base staging/physical`.

The builder traces the replacement pixels, matches the four previously identified corners, checks the side paths against the raster, and marks their support for review. It preserves explicit uncertainty regions in their original photograph frame. New reviewed side definitions can replace these regions. The builder refreshes the panel mask and any component union, edge-relative locator samples and contact review flags. The current cut-profile and foldout readers derive their comparisons and envelopes from the active revision. Original photo-native marks and manual panel and fold locations retain their recorded positions. The bifolium cut study and previous comparison reports remain pinned historical observations.

An open-page mask does not enter the closed-book surface fit. A revised exterior trace changes only surfaces that consume it. Revised metric dimensions affect the named leaf. Global calibration or grid spacing applies to all modeled leaves. The full build recomputes every leaf and edge-relative sample from its stored inputs.

The Rosettes classifier and stain layers also use the four f85/86 captures. After updating those captures, run `python publish/import_masks.py --rebuild-rosettes` in the authoring checkout. The publisher checks the recorded capture hashes to prevent releasing mismatched masks. See [Rosettes inputs and rebuilds](ILLUSTRATION_MASKS.md#rebuild).

## Batch revisions and reviewed sides

Keep a revision JSON next to its input files. This creates a batch entry with the correct expected parent and source checksum.

```python
import json
from pathlib import Path
from vmsspatial import physical

data = physical.load()
mask = data.mask("f5r")
entry = dict(source_id=mask["source_id"], source_sha256=mask["source_sha256"],
             component_id=mask["component_id"], parent_sha256=mask["path"].stem,
             mask="revised-f5r.png")
Path("revision.json").write_text(json.dumps({"schema": 1, "masks": [entry]}, indent=2))
```

Run `vmsspatial physical-data plan --inputs revision.json`, then substitute `build`. Add `--full` to rebuild all metric surfaces and locator samples. The build verifies the complete object set and the public geometry readers before replacing the active index. A stale parent or conflicting concurrent publication stops the change. Objects are named by SHA-256 so an existing reader can finish against its original index.

| Revision field | Expected input |
| --- | --- |
| `masks[].edges` | Optional path to JSON with `top`, `outer`, `bottom` and `fold` records in the same format as the captured component’s `edges`. Use it when the old corner order or boundary roles cannot be reconciled automatically. Supply source-native band polygons and span intervals where appropriate. |
| `support[]` | Each decision names `source_id`, `parent_capture` (the current index reference), observed-span `id`, `status` and a `reason`. Status may be `reviewed`, `provisional` or `withdrawn`. |
| `traces[]` | Each entry names `view` (`head`, `tail`, or `fore`), its current object reference as `parent`, and a `file` containing the updated exterior trace object in the saved format. The portable builder starts from traced lines. The upstream exterior photo-tracing workflow is documented in the [inventory](PHYSICAL_GEOMETRY_PLAN.md). |
| `model` | Object with `parent` equal to `data.index['model_recipe']`. Optional `dimensions` maps a leaf such as `f5` to [width, height] in mm. Optional `settings` replaces named calibration or grid parameters. Read the current model recipe to inspect their values. |

## Publish a revision

From the toolkit root, `python publish/publish.py --dry-run` assembles the exact release and runs the Python and viewer tests in a temporary standalone checkout. Inspect the reported additions, changes and removals. `python publish/publish.py --keep-history --push` publishes the configured repository with its version tag. To import a fresh baseline from the original research workspace, use `python publish/import_physical.py --prepare-products` there. It verifies the source mask hashes and compares every rebuilt edge curve and height grid to the saved numerical products. The portable rebuild commands use the released data directly.
