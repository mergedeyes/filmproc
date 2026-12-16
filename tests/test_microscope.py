import numpy as np

from film_processor.microscope import Grains, _dye_clouds


def test_dye_clouds_match_the_sum_of_gaussians():
    # Three clouds of two sizes, one centred just outside the field: it must still reach in.
    x = np.array([-3.0, 2.2, 10.6])
    y = np.array([1.0, -4.1, 0.5])
    cloud = np.array([4.0, 3.2, 4.0])
    weight = np.array([0.5, 0.3, 0.8])
    n = x.size
    grains = Grains(x=x, y=y, diameter=np.ones(n), hits=np.zeros(n), developed=np.ones(n),
                    layer=np.zeros(n), cloud_um=cloud, covering=np.ones(n),
                    tabular=np.zeros(n, bool), rotation=np.zeros(n))
    size, px_um = 400, 0.05  # a 20 µm field, finer than the clouds' grid
    got = _dye_clouds(grains, weight, size, px_um)

    centres = (np.arange(size) + 0.5) * px_um - size * px_um / 2
    yy, xx = np.meshgrid(centres, centres, indexing="ij")
    want = np.zeros((size, size))
    for xi, yi, c, w in zip(x, y, cloud, weight, strict=True):
        sigma = c / 4
        r2 = (xx - xi) ** 2 + (yy - yi) ** 2
        want += w * np.exp(-r2 / (2 * sigma**2)) / (2 * np.pi * sigma**2)
    assert np.abs(got - want).max() < 0.01 * want.max()
    assert got[:, -1].max() > 0.05 * want.max()  # the cloud outside reaches the right edge
