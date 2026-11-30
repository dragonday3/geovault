"""Re-identification experiment library (P3-5): synthetic population, location-privacy
mechanisms, attacks and utility measures. Used by reidentification.ipynb; tested by
test_reid_lib.py. All randomness is seeded, so results are reproducible.

Everything works in each city's metric CRS (the same local_srid GeoVault cloaks in):
Melbourne EPSG:7855 (GDA2020 / MGA 55), Bengaluru and Ahmedabad EPSG:32643 (UTM 43N).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

DATA = Path(__file__).resolve().parents[1] / "data" / "raw"

CITIES = {
    # code: (bounds lon/lat from migrations 0002/0009, local_srid, OSM snapshot, target users)
    "melbourne": ((144.80, -37.95, 145.10, -37.70), 7855, "osm-melbourne", 70),
    "bengaluru": ((77.35, 12.75, 77.90, 13.20), 32643, "osm-bengaluru", 70),
    "ahmedabad": ((72.40, 22.90, 72.75, 23.20), 32643, "osm-ahmedabad", 60),
}


# --------------------------------------------------------------------------- geometry


def load_places_xy(city: str) -> np.ndarray:
    """Real public places of a city (OSM snapshot), projected to metres. A density proxy."""
    (w, s, e, n), srid, snapshot, _ = CITIES[city]
    features = json.loads((DATA / f"{snapshot}.geojson").read_text(encoding="utf-8"))["features"]
    lonlat = np.array(
        [f["geometry"]["coordinates"][:2] for f in features if f.get("geometry", {}).get("type") == "Point"]
    )
    inside = (lonlat[:, 0] >= w) & (lonlat[:, 0] <= e) & (lonlat[:, 1] >= s) & (lonlat[:, 1] <= n)
    fwd = Transformer.from_crs(4326, srid, always_xy=True)
    x, y = fwd.transform(lonlat[inside, 0], lonlat[inside, 1])
    return np.column_stack([x, y])


def grid_snap(xy: np.ndarray, cell_m: float) -> np.ndarray:
    """GeoVault's cloak_point() in metric CRS: floor(v / s) * s + s / 2 (migration 0007)."""
    return np.floor(xy / cell_m) * cell_m + cell_m / 2.0


GRID_MEAN_ERROR_FACTOR = (
    np.sqrt(2) + np.log(1 + np.sqrt(2))
) / 6  # E|U - centre| / side, U uniform in a square


def laplace_epsilon_matching_grid(cell_m: float) -> float:
    """Planar Laplace has mean displacement 2/eps; match it to the grid's mean error."""
    return 2.0 / (GRID_MEAN_ERROR_FACTOR * cell_m)


def planar_laplace(xy: np.ndarray, eps: float, rng: np.random.Generator) -> np.ndarray:
    """Geo-indistinguishability (Andres et al. 2013): radius ~ Gamma(2, 1/eps), uniform angle."""
    r = rng.gamma(2.0, 1.0 / eps, size=len(xy))
    theta = rng.uniform(0, 2 * np.pi, size=len(xy))
    return xy + np.column_stack([r * np.cos(theta), r * np.sin(theta)])


def _cell_keys(xy: np.ndarray, size: float) -> np.ndarray:
    ij = np.floor(xy / size).astype(np.int64)
    return ij[:, 0] * 10_000_000 + ij[:, 1]


def k_anon_cloak(xy: np.ndarray, residents: np.ndarray, k: int, base_m: float = 100.0, levels: int = 9):
    """Spatial k-anonymity (Gruteser & Grunwald 2003): release the centre of the smallest aligned
    square (100 m, 200 m, ... doubling) holding at least k residents. Returns (points, cell size)."""
    out = np.empty_like(xy, dtype=float)
    sizes = np.full(len(xy), np.nan)
    pending = np.ones(len(xy), dtype=bool)
    for j in range(levels):
        size = base_m * 2**j
        keys, counts = np.unique(_cell_keys(residents, size), return_counts=True)
        pk = _cell_keys(xy[pending], size)
        pos = np.clip(np.searchsorted(keys, pk), 0, len(keys) - 1)
        n = np.where(keys[pos] == pk, counts[pos], 0)
        ok = n >= k
        idx = np.flatnonzero(pending)[ok]
        out[idx] = grid_snap(xy[idx], size)
        sizes[idx] = size
        pending[idx] = False
        if not pending.any():
            break
    if pending.any():  # still under k at the largest level: release the largest cell anyway
        size = base_m * 2 ** (levels - 1)
        out[pending] = grid_snap(xy[pending], size)
        sizes[pending] = size
    return out, sizes


# --------------------------------------------------------------------------- population


@dataclass
class Population:
    city: str
    places: np.ndarray  # real places (metres)
    residents: np.ndarray  # background residents' homes (metres)
    homes: np.ndarray  # target users
    works: np.ndarray
    checkins: pd.DataFrame  # user, day, hour, anchor (0 home, 1 work, 2+ poi), x, y


def _jittered_sample(rng, places, n, sd):
    pick = places[rng.integers(0, len(places), size=n)]
    return pick + rng.normal(0, sd, size=(n, 2))


def make_population(city: str, seed: int = 7, residents: int = 5000, days: int = 28) -> Population:
    rng = np.random.default_rng([seed, list(CITIES).index(city)])
    places = load_places_xy(city)
    n_users = CITIES[city][3]
    res = _jittered_sample(rng, places, residents, 150)
    homes = _jittered_sample(rng, places, n_users, 150)
    works = _jittered_sample(rng, places, n_users, 75)
    rows = []
    for u in range(n_users):
        nearby = places[np.hypot(*(places - homes[u]).T) < 5000]
        pool = nearby if len(nearby) >= 10 else places
        pois = pool[rng.integers(0, len(pool), size=12)]  # the user's habitual places
        for d in range(days):
            weekday = d % 7 < 5
            rows += [(u, d, 1, 0, *homes[u]), (u, d, 22, 0, *homes[u])]
            if weekday:
                rows += [(u, d, 11, 1, *works[u]), (u, d, 15, 1, *works[u])]
            for _ in range(rng.integers(1, 4)):
                a = int(rng.integers(0, len(pois)))
                rows.append((u, d, int(rng.integers(8, 21)), 2 + a, *pois[a]))
    df = pd.DataFrame(rows, columns=["user", "day", "hour", "anchor", "x", "y"])
    return Population(city, places, res, homes, works, df)


# --------------------------------------------------------------------------- mechanisms


def mechanisms():
    """(name, family, parameter) for every release mechanism compared."""
    out = [("raw", "none", 0)]
    for s in (100, 250, 500, 1000):
        out.append((f"grid {s} m", "grid", s))
    for s in (100, 500, 1000):
        out.append((f"laplace fresh ~{s} m", "laplace_fresh", s))
        out.append((f"laplace fixed ~{s} m", "laplace_fixed", s))
    for k in (10, 50, 200):
        out.append((f"k-anon k={k}", "kanon", k))
    return out


def release(pop: Population, family: str, param: float, seed: int = 11) -> np.ndarray:
    xy = pop.checkins[["x", "y"]].to_numpy()
    rng = np.random.default_rng(seed)
    if family == "none":
        return xy.copy()
    if family == "grid":
        return grid_snap(xy, param)
    eps = laplace_epsilon_matching_grid(param) if family.startswith("laplace") else None
    if family == "laplace_fresh":  # new noise on every release
        return planar_laplace(xy, eps, rng)
    if family == "laplace_fixed":  # one noise draw per (user, place), reused on every release
        keys = pop.checkins["user"].to_numpy() * 1000 + pop.checkins["anchor"].to_numpy()
        uniq, inv = np.unique(keys, return_inverse=True)
        anchors_xy = np.zeros((len(uniq), 2))
        anchors_xy[inv] = xy
        return planar_laplace(anchors_xy, eps, rng)[inv]
    if family == "kanon":
        return k_anon_cloak(xy, pop.residents, int(param))[0]
    raise ValueError(family)


# --------------------------------------------------------------------------- attacks and utility


def infer_anchor(pop: Population, released: np.ndarray, hours: tuple[int, ...]) -> np.ndarray:
    """Attacker's estimate of each user's home (night hours) or work (office hours): the
    median of released points at those hours. Averages away fresh noise; cannot undo a grid."""
    df = pop.checkins.assign(rx=released[:, 0], ry=released[:, 1])
    sel = df[df["hour"].isin(hours)].groupby("user")[["rx", "ry"]].median()
    return sel.reindex(range(len(pop.homes))).to_numpy()


def link(pop: Population, home_est: np.ndarray, work_est: np.ndarray) -> float:
    """Linkage attack: the attacker knows every target's true home and work (strong auxiliary
    data) and assigns each pseudonymous trace to the closest (home, work) pair. Returns the
    re-identification rate (fraction linked to the right person)."""
    cost = np.hypot(*(home_est[:, None, :] - pop.homes[None, :, :]).transpose(2, 0, 1)) + np.hypot(
        *(work_est[:, None, :] - pop.works[None, :, :]).transpose(2, 0, 1)
    )
    return float((cost.argmin(axis=1) == np.arange(len(pop.homes))).mean())


def link_home_in_population(pop: Population, home_est: np.ndarray) -> float:
    """Harder, fairer linkage: match each inferred home against EVERY resident's home
    (background residents + targets), not just the targets. Re-identified if the nearest home
    is the true user's. Approximates 'how unique is this home location in the city'."""
    everyone = np.vstack([pop.residents, pop.homes])
    offset = len(pop.residents)
    hits = 0
    for i in range(0, len(home_est), 50):
        d = np.hypot(*(home_est[i : i + 50, None, :] - everyone[None, :, :]).transpose(2, 0, 1))
        hits += int((d.argmin(axis=1) == offset + np.arange(i, i + len(d))).sum())
    return hits / len(home_est)


def nearby_jaccard(
    places: np.ndarray, true_xy: np.ndarray, rel_xy: np.ndarray, radius: float = 1000
) -> float:
    """Utility of a 'places near me' search run on the released point instead of the truth:
    mean Jaccard overlap of the two result sets."""
    scores = []
    for i in range(0, len(true_xy), 200):
        t, r = true_xy[i : i + 200], rel_xy[i : i + 200]
        a = np.hypot(*(places[None, :, :] - t[:, None, :]).transpose(2, 0, 1)) < radius
        b = np.hypot(*(places[None, :, :] - r[:, None, :]).transpose(2, 0, 1)) < radius
        inter, union = (a & b).sum(1), (a | b).sum(1)
        scores.append(np.where(union > 0, inter / np.maximum(union, 1), 1.0))
    return float(np.concatenate(scores).mean())


def single_release_anonymity(pop: Population, cell_m: float) -> np.ndarray:
    """GeoVault's actual exposure: a user shares their home once, cloaked to a grid cell. The
    anonymity set is everyone (residents + targets) whose home lies in that same cell."""
    everyone = np.vstack([pop.residents, pop.homes])
    keys, counts = np.unique(_cell_keys(everyone, cell_m), return_counts=True)
    pos = np.searchsorted(keys, _cell_keys(pop.homes, cell_m))
    return counts[pos]
