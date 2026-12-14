import pytest

from vmsspatial import edge_stack, physical


def test_edge_stack_matches_current_traces():
    data = physical.load()
    root = data.root.parent / 'edge_stack'
    files = edge_stack.inventory(root, data.index['exterior'])
    assert len(files) == 31
    with pytest.raises(ValueError, match='trace changed'):
        edge_stack.inventory(root, dict(data.index['exterior'], tail='changed'))


@pytest.mark.parametrize('view', edge_stack.VIEWS)
def test_exterior_leaf_labels(view):
    pytest.importorskip('PIL.Image')
    photo = edge_stack.load(view)
    assert photo.path('ply').name == f'{view}_ply_mask.png'
    assert photo.mask('void').dtype.name == 'uint16'
    assert photo.leaf_mask('f27').any()
    assert photo.leaf_mask('f68').any() == (view != 'fore')
    assert photo.leaf_mask('f85', ply='flap').any()
    assert photo.mask('surface').any() == (view == 'head')
    with pytest.raises(KeyError):
        photo.leaf_mask('f12')
    with pytest.raises(ValueError):
        photo.path('../other')
