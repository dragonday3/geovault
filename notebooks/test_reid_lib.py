"""Checks that the experiment measures what it claims to."""

import numpy as np
import pytest
from reid_lib import (
    GRID_MEAN_ERROR_FACTOR,
    grid_snap,
    k_anon_cloak,
    laplace_epsilon_matching_grid,
    link,
    link_home_in_population,
    make_population,
    planar_laplace,
)


def test_grid_snap_matches_geovault_cloak_point():
    # cloak_point: floor(v / s) * s + s / 2 in the metric CRS (migration 0007)
    xy = np.array([[321_234.5, 5_812_999.9], [-10.0, 99.9]])
    assert np.allclose(grid_snap(xy, 500), [[321_250.0, 5_812_750.0], [-250.0, 250.0]])


@pytest.mark.parametrize("s", [100, 500, 1000])
def test_grid_error_bound_and_mean(s):
    rng = np.random.default_rng(0)
    xy = rng.uniform(0, 50_000, size=(200_000, 2))
    d = np.hypot(*(grid_snap(xy, s) - xy).T)
    assert d.max() <= s * np.sqrt(2) / 2 + 1e-6
    assert abs(d.mean() / s - GRID_MEAN_ERROR_FACTOR) < 0.005


def test_laplace_is_matched_to_grid_mean_error():
    rng = np.random.default_rng(1)
    eps = laplace_epsilon_matching_grid(500)
    d = np.hypot(*(planar_laplace(np.zeros((200_000, 2)), eps, rng)).T)
    assert abs(d.mean() - GRID_MEAN_ERROR_FACTOR * 500) / (GRID_MEAN_ERROR_FACTOR * 500) < 0.01


def test_k_anon_cells_hold_at_least_k_residents():
    rng = np.random.default_rng(2)
    residents = rng.normal(0, 3000, size=(5000, 2))
    pts = rng.normal(0, 3000, size=(500, 2))
    out, sizes = k_anon_cloak(pts, residents, k=50)
    for p, s in zip(out, sizes, strict=True):
        inside = (np.abs(residents - p) <= s / 2).all(axis=1).sum()
        assert inside >= 50 or s == 100 * 2**8


def test_linkage_is_perfect_on_raw_data_and_near_chance_on_noise():
    pop = make_population("ahmedabad", residents=500, days=7)
    n = len(pop.homes)
    assert link(pop, pop.homes, pop.works) == 1.0
    rng = np.random.default_rng(3)
    shuffled = rng.permutation(n)
    assert link(pop, pop.homes[shuffled], pop.works[shuffled]) < 0.2


def test_population_linkage_is_perfect_on_raw_homes_and_lower_on_coarse_grid():
    pop = make_population("ahmedabad", residents=2000, days=7)
    assert link_home_in_population(pop, pop.homes) == 1.0
    assert link_home_in_population(pop, grid_snap(pop.homes, 1000)) < 0.5
