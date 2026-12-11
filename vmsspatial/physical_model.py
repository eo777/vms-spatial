"""Reproduce the edge-stack study's closed-book Coons surface in its own leaf frame."""
import numpy as np


def metric_edge(name, line, settings, width, height):
    from scipy.ndimage import gaussian_filter1d

    xy = np.asarray(line['xy'], dtype=float)
    x, y = xy.T
    if name == 'fore':
        u, s = y, x
    else:
        u = x
        s = settings['head_image_height'] - 1 - y if name == 'head' else y
    order = np.argsort(u)
    u, s = u[order], s[order]

    def intervals(spans):
        keep = np.zeros(len(u), dtype=bool)
        for start, stop in spans:
            keep |= (u >= start) & (u <= stop)
        return keep

    seen = intervals(line['on_gap'])
    drawn = intervals(line.get('drawn', [[u[0], u[-1]]]))
    u, s, seen = u[drawn], s[drawn], seen[drawn]
    px = settings['px_per_mm']
    if name == 'fore':
        p = (u - settings['fore_top_u']) / px
        limit = height
    else:
        p = (u - settings['spine_fold_u'][name]) / px - settings['scan_offset_mm']
        limit = width
    keep = (p >= -.5) & (p <= limit)
    if keep.sum() < 2:
        raise ValueError('Insufficient drawn extent on ' + name)
    sigma = max(settings['smooth_mm'] * px / max(np.median(np.diff(u)), 1.), .5)
    z = gaussian_filter1d(s, sigma, mode='nearest') / px
    return p[keep], z[keep], seen[keep]


def surface_grid(curves, width, height, step):
    x = np.arange(0., width + 1e-6, step)
    y = np.arange(0., height + 1e-6, step)
    if min(len(x), len(y)) < 2:
        raise ValueError('Dimensions must cover at least one grid cell')

    def wave(name, positions):
        p, z, _ = curves[name]
        a = np.median(z[p <= p[0] + 6.])
        b = np.median(z[p >= p[-1] - 6.])
        slope = (b - a) / max(p[-1] - p[0], 1e-6)
        return np.interp(positions, p, z - (a + slope * (p - p[0])))

    h, t, f = wave('head', x), wave('tail', x), wave('fore', y)
    g = np.linspace(h[0], t[0], len(y))
    f += np.linspace(h[-1] - f[0], t[-1] - f[-1], len(y))
    u, v = (x / x[-1])[None, :], (y / y[-1])[:, None]
    z = (1-v)*h + v*t + (1-u)*g[:, None] + u*f[:, None]
    return z - ((1-u)*(1-v)*h[0] + u*(1-v)*h[-1] + (1-u)*v*t[0] + u*v*t[-1])


def rebuild(leaf, lines, dimensions, settings):
    width, height = dimensions
    step = settings['grid_mm']
    if not all(np.isfinite(x) and x > 0 for x in (width, height, step)):
        raise ValueError('Invalid metric dimensions or grid spacing')
    if ((1 + int(width/step)) * (1 + int(height/step)) > 1000000 or
            not all(np.isfinite(settings[k]) and settings[k] > 0 for k in ('px_per_mm', 'smooth_mm', 'head_image_height'))):
        raise ValueError('Invalid calibration or grid too large for the portable model')
    curves = {v: metric_edge(v, lines[v], settings, width, height) for v in ('head', 'tail', 'fore')}
    z = surface_grid(curves, width, height, step)

    def rounded(array):
        return [round(float(x), 2) for x in array]

    edges = {}
    for view, (p, depth, seen) in curves.items():
        edges[view] = dict(p_mm=rounded(p), z_mm=rounded(depth), seen=seen.astype(int).tolist(),
                           seen_share=round(float(seen.mean()), 2))
    return dict(leaf=leaf, grid_mm=step, nx=z.shape[1], ny=z.shape[0], width_mm=round(width, 1),
                height_mm=round(height, 1), edges=edges, warp_mm=[rounded(row) for row in z],
                rms_mm=round(float(z.std()), 2), peak_mm=round(float(np.abs(z).max()), 2),
                frame='closed_leaf_mm', x_axis='fold toward fore-edge', y_axis='head toward tail',
                z_axis='positive toward back cover', interior='interpolated')
