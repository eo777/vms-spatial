# Exterior masks of the closed manuscript

Open [Edges](https://eo777.github.io/vms-spatial/viewer/edges.html) to explore the photographs. Hover over a band to identify it. Click or tap to hold a highlight. Select a folio to highlight all of its assigned panels and keep that selection while changing views. Try [f27 at the head](https://eo777.github.io/vms-spatial/viewer/edges.html#view=head&folio=f27), [f27 at the tail](https://eo777.github.io/vms-spatial/viewer/edges.html#view=tail&folio=f27) or [f27 at the fore-edge](https://eo777.github.io/vms-spatial/viewer/edges.html#view=fore&folio=f27).

The [data directory](../data/manuscript/edge_stack) contains the original 18 grayscale label PNGs and the study’s assignment, sheet, gap and coverage records. **How to read the masks & downloads** links to the files for the current view. The original photographs come from [Beinecke MS 408, Yale University Library](https://collections.library.yale.edu/catalog/2002046). The viewer loads the selected photograph from Yale and can display the label maps independently.

| View | Yale image | Native dimensions | Front cover | Strip records | Void IDs |
| --- | --- | --- | --- | ---: | ---: |
| Head | 11868207 | 2829 × 1221 | Bottom | 122 | 470 |
| Tail | 11868208 | 2875 × 1237 | Top | 122 | 438 |
| Fore-edge | 11868209 | 1255 × 3838 | Left | 117 | 231 |

The viewer turns the fore-edge counterclockwise on wide displays. All files use the original photograph’s coordinates, with x increasing rightward and y downward from the upper left. Arrays are indexed by `[y, x]`. The small cyan pointers locate the ends of selected bands when zoomed out. They are drawn separately from the mask.

## Reading labels

A ply is one thickness in the stack. An ordinary leaf has one ply. A foldout can contribute several. There are 102 numbered leaves in the assignment records. The estimated boundaries between tightly pressed leaves can be uncertain. Hidden panels may have records without visible pixels. In particular, the fore-edge of f68 is covered by f67. Some foldout panels stop short of the fore-edge.

The file prefix is `head`, `tail` or `fore`. Zero denotes background or no assignment in a given layer. The browser colours aid identification. Use the original PNG values for analysis.

| Filename ending | Stored values |
| --- | --- |
| `_ply_mask.png` | Individual layer in the main stack. Match each nonzero leaf value to `index + 1` in `_plies.json.gz`. Values 1 and 125 identify the front and back covers. |
| `_fold_mask.png` | Same labels around folds and beyond traced ends. These pixels are disjoint from the ply mask. The Leaves view combines the two. |
| `_quire_mask.png` | Quire number, with 100 for the back cover. |
| `_bifolium_mask.png` | Sheet number matching `bifolium_number` on the strip record. |
| `_surface_mask.png` | 1 for recessed surfaces and 2 for projecting margins. Only the head has marked areas. The original tail and fore-edge masks are all zero. |
| `_void_mask.png` | **16-bit** gap identifier, matching `id` in `_voids.json.gz`. Preserve the full integer range. |

The compressed JSON files preserve the original records. `_plies.json.gz` includes strip boundaries, orientation, fold and visibility information. `_sheets.json.gz` follows sheets around the spine where available. `_voids.json.gz` identifies neighbouring leaves and records gap areas. `_coverage.json.gz` summarizes coverage. The catalogue links to the corresponding exterior trace under [physical data](PHYSICAL_DATA.md).

## Python

Install the toolkit with its images extra for PNG access. This example reads the labels directly, without a network request.

```python
from vmsspatial import edge_stack

head = edge_stack.load("head")
mask = head.leaf_mask("f27")                  # includes folded ends
panel = head.leaf_mask("f85", ply="flap")
gaps = head.mask("void")                     # uint16
records = head.table("voids")["voids"]
path = head.path("bifolium")                 # verified original PNG
```

## Updating and publishing

Run `python publish/import_edge_stack.py --source <edge_stack_output>` from the toolkit after regenerating the study products. In the authoring workspace the source defaults to the original study’s `out` directory. The importer verifies the three saved line sets against the active physical traces, checks the label relationships and gap areas, then updates the PNGs, compressed tables, catalogue and data manifest. An open-page mask edit alone does not change these exterior assignments.

For a revised exterior tracing, rebuild the corresponding original study masks and [update the physical traces](PHYSICAL_DATA.md) before importing. A changed photograph requires a fresh registration and source checksum. The publisher rejects a mismatch between the masks’ recorded trace and the active trace, or changed files that do not match the catalogue and toolkit manifest. Run `vmsspatial verify-data` to check the installed files.
