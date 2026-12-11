"""Exercise the public release and revision paths with disposable copies of real inputs."""
from collections import Counter
from copy import deepcopy
import json

import numpy as np
import pytest

from vmsspatial import physical as ph, physical_build as builder
from vmsspatial import page_edges, cut_profiles


def test_git_release_tracks_registered_masks_and_catches_omissions(tmp_path):
    import shutil
    import subprocess
    from pathlib import Path
    from publish import publish
    if not shutil.which('git'):
        pytest.skip('The publishing check requires Git')
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'core.longpaths', 'true'], check=True)
    shutil.copyfile(Path(__file__).resolve().parents[1]/'.gitignore', tmp_path/'.gitignore')
    mask = 'data/manuscript/physical/objects/' + '0'*64 + '.png'
    ph.write_atomic(tmp_path/mask, b'release fixture')
    ph.write_atomic(tmp_path/'private.png', b'ignored fixture')
    manifest = tmp_path/publish.MANIFEST
    manifest.write_text(json.dumps({'files': {mask: 'fixture'}}))
    publish.stage_release(tmp_path)
    manifest.write_text(json.dumps({'files': {'private.png': 'fixture'}}))
    with pytest.raises(publish.PublishError, match='Git omitted'):
        publish.stage_release(tmp_path)


def test_released_evidence_and_frames():
    data = ph.load()
    assert (len(data.index['captures']), len(data.index['mask_paths']), len(data.index['surfaces'])) == (204, 738, 59)
    counts = Counter(obs['status'] for sid in data.index['captures'] for obs in data.capture(sid)['damage']
                     if obs['family'] == 'Lower-region crease')
    assert counts == {'clear': 15, 'possible': 19, 'none': 84}
    assert data.mask('f5r')['path'].read_bytes().startswith(b'\x89PNG')
    assert any(row['kind'] == 'samples' for row in data.observations('f32v'))
    assert data.surface('f116') is None
    assert not data.captures('f116v')[0]['registrations'].get('f116v')
    assert data.captures('f85v1')[0]['panels']


@pytest.fixture
def small_release(tmp_path):
    source = ph.load()
    index = deepcopy(source.index)
    cap = source.captures('f5r')[0]
    other = source.captures('f5v')[0]
    ids = (cap['source_id'], other['source_id'])
    index.update(captures={key:index['captures'][key] for key in ids},
                 folios={'f5r':[ids[0]], 'f5v':[ids[1]]},
                 surfaces={leaf:index['surfaces'][leaf] for leaf in ('f5','f6')})
    keys = {key for c in [cap,other] for s in c['components'] for key in s['mask_keys'].values()}
    index['mask_paths'] = {key:index['mask_paths'][key] for key in keys}
    root = tmp_path/'fixture'
    for asset in ph.inventory(source.root, index):
        ph.write_atomic(root/asset, (source.root/asset).read_bytes())
    builder.commit_index(root, index, None)
    return ph.load(root)


def test_mask_build_updates_public_readers_and_matches_full(small_release, tmp_path):
    cv2 = pytest.importorskip('cv2')
    pytest.importorskip('scipy')
    data = small_release
    old = data.mask('f5r')
    image = builder.decode(old['path'].read_bytes())
    y = image.shape[0]//2
    x = int(np.flatnonzero(image[y])[-1])
    cv2.circle(image, (x,y), 7, 0, -1)
    replacement = tmp_path/'revised.png'
    assert cv2.imwrite(str(replacement), image)
    change = dict(source_id=old['source_id'], component_id=old['component_id'],
                  source_sha256=old['source_sha256'], parent_sha256=old['path'].stem, mask=replacement.name)
    recipe = {'masks':[change]}
    work, _ = builder.plan(data, recipe, tmp_path)
    assert work['profiles'] == [old['component_id']] and work['surfaces'] == []
    dest = tmp_path/'incremental'
    builder.build(data, recipe, tmp_path, dest)
    current = ph.load(dest)
    mask = current.mask('f5r')
    assert mask['path'].read_bytes() == replacement.read_bytes()
    assert current.index['surfaces'] == data.index['surfaces']
    assert current.mask('f5v')['path'].name == data.mask('f5v')['path'].name
    assert all(s['needs_review'] for s in current.capture(old['source_id'])['observed'])
    # Exercise normal public loaders, including the existing outline/profile validators.
    atlas = page_edges.load(physical_data=current)
    assert atlas.mask('f5r')['path'] == mask['path']
    assert atlas.outlines('f5r')[0]['envelope_mask']['sha256'] == mask['path'].stem
    profile = cut_profiles.load(physical_data=current).profile('f5r')
    assert all(not side['supported_spans'] for side in profile['edges'].values())
    builder.build(data, recipe, tmp_path, tmp_path/'full', full=True)
    assert ph.load(tmp_path/'full').index == current.index
    before = (dest/'index.json').read_bytes()
    assert builder.build(current, recipe, tmp_path, dest)['masks'] == []
    assert (dest/'index.json').read_bytes() == before
    replacement.write_bytes(b'bad mask')
    with pytest.raises(ValueError):
        builder.build(current, recipe, tmp_path, dest)
    assert (dest/'index.json').read_bytes() == before
    with pytest.raises(ValueError, match='Concurrent'):
        builder.commit_index(dest, data.index, before=b'stale')


def test_trace_calibration_and_support_dependencies(small_release, tmp_path):
    pytest.importorskip('scipy')
    data = small_release
    original = data.captures('f5r')[0]
    sid = original['source_id']
    span = original['observed'][0]['id']
    ref = data.index['exterior']['head']
    trace = ph.read_object(data.root, ref)
    row = next(r for r in trace['lines'] if r['in_front_of'] == 'f5' and 'f1 to f66' in r['block'])
    for pt in row['xy'][len(row['xy'])//3:len(row['xy'])//2]:
        pt[1] += 2
    (tmp_path/'head.json').write_text(json.dumps(trace))
    edit = dict(view='head', parent=ref, file='head.json')
    recipe = dict(traces=[edit],support=[dict(source_id=sid,id=span,status='withdrawn',
                                              parent_capture=data.index['captures'][sid],reason='fixture')])
    dest = tmp_path/'changed'
    work = builder.build(data, recipe, tmp_path, dest)
    assert work['surfaces'] == ['f5'] and work['captures'] == [sid]
    current = ph.load(dest)
    assert current.index['surfaces']['f5'] != data.index['surfaces']['f5']
    assert current.index['surfaces']['f6'] == data.index['surfaces']['f6']
    assert current.capture(sid)['components'] == original['components']
    assert next(s for s in current.capture(sid)['observed'] if s['id']==span)['status'] == 'withdrawn'
    builder.build(data, recipe, tmp_path, tmp_path/'full', full=True)
    assert current.index == ph.load(tmp_path/'full').index
    model = ph.read_object(data.root, data.index['model_recipe'])
    w,h = model['dimensions']['f6']
    plan, _ = builder.plan(data, dict(model=dict(parent=data.index['model_recipe'], dimensions={'f6':[w+1,h]})), tmp_path)
    assert plan['surfaces'] == ['f6'] and not plan['captures']
