"""Source-frame access to cached first-pass labels must preserve exposed marks."""
import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

from vmsspatial.page_edges import EdgeDataError

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / 'research/bifolium_drift_20261030/msi_parchment/page_edges/classification_support.py'
if not MODULE.is_file():
    pytest.skip('Research-only classifier adapter', allow_module_level=True)
spec = importlib.util.spec_from_file_location('classification_support', MODULE)
support_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support_module)


@pytest.fixture
def support(tmp_path):
    source = dict(id='yale:1', frame='image', warp='recorded', width=100, height=50, native_size=[200, 100])
    unit = dict(id='test', photo=[80, 50], matrix=[[-1, 0, 119], [0, 1, 5], [0, 0, 1]])
    geometry = dict(source=dict(image_id='1'), original_size=[200, 100], scale=.5, x_offset=20)
    material = np.ones((60, 120), np.uint8)
    material[25, 99] = 2
    material[35, 69] = 3
    material[25, 79] = 0
    outline = np.ones_like(material)
    outline[25, 99] = 0
    final = material.copy()
    final[25, 99] = 0
    condition = np.zeros((60, 120, 3), np.uint8)
    condition[:] = [128, 64, 32]
    for name, array in [('material_first', material), ('condition_first', condition), ('outline', outline), ('material', final)]:
        assert cv2.imwrite(str(tmp_path / f'test_{name}.png'), array)
    return support_module.PanelSupport(source, unit, geometry, tmp_path)


def test_crop_offset_is_after_resize_and_verso_is_not_mirrored_twice(support):
    # Named source is half-size native. Native (80,40) -> resized (40,20)
    # -> cropped (20,20) -> reflected panel (99,25). No second reflection.
    result = support.sample([[40, 20], [70, 30]])
    assert result['samples'][0]['panel_point'] == pytest.approx([99, 25])
    assert result['samples'][0]['material_first'] == 2
    assert result['samples'][1]['panel_point'] == pytest.approx([69, 35])
    assert result['samples'][1]['material_first'] == 3
    assert result['coverage'] == 1


def test_outside_old_outline_mark_is_preserved_and_final_mask_is_diagnostic(support):
    result = support.patch_profile([40, 20, 41, 21])
    assert result['material_first'][0]['label'] == 'text ink'
    assert result['outside_old_outline_samples'] == 1
    assert result['first_pass_marks_outside_old_outline'] == 1
    assert result['first_pass_marks_zeroed_in_final'] == 1
    assert result['final_material_diagnostic'][0]['code'] == 0
    assert result['condition_parchment_samples'] == 0
    assert result['condition_parchment_mean'] is None


def test_no_panel_support_is_not_classifier_off_page(support):
    result = support.sample([[0, 0], [60, 20]])
    assert result['samples'][0]['covered'] is False
    assert 'material_first' not in result['samples'][0]
    assert result['samples'][1]['covered'] is True
    assert result['samples'][1]['material_first'] == 0
    assert result['coverage'] == .5


def test_source_patch_retains_coordinate_grid_and_hashes(support):
    patch = support.warp_patch([39.2, 19.2, 42.2, 22.2])
    assert patch['x'].tolist() == [40, 41, 42]
    assert patch['y'].tolist() == [20, 21, 22]
    assert patch['layers']['material_first'][0, 0] == 2
    assert all(len(r['sha256']) == 64 for r in patch['provenance']['files'].values())


def test_changed_source_frame_is_rejected(support):
    wrong = dict(support.source, id='yale:2')
    geometry = dict(source=dict(image_id='1'), original_size=[200, 100], scale=.5, x_offset=20)
    with pytest.raises(EdgeDataError, match='another source'):
        support_module.source_to_panel_matrix(wrong, support.unit, geometry)
    wrong = dict(support.source, warp='flat')
    with pytest.raises(EdgeDataError, match='recorded source-image'):
        support_module.source_to_panel_matrix(wrong, support.unit, geometry)


def test_bounded_sampling_prevents_accidental_full_raster_allocation(support):
    with pytest.raises(EdgeDataError, match='max_samples'):
        support.warp_patch([0, 0, 10000, 10000])
