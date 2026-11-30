# Re-identification experiment: how well does GeoVault's cloaking protect people?

A synthetic study (P3-5) comparing GeoVault's grid cloaking with the two best-known
alternatives: planar Laplace noise (geo-indistinguishability) and k-anonymity spatial
cloaking. Each was attacked the way a real adversary would. The full method, code and output
are in **[notebooks/reidentification.ipynb](../../notebooks/reidentification.ipynb)**, which
is executed and committed with its outputs. The library is
[`notebooks/reid_lib.py`](../../notebooks/reid_lib.py), with tests in
[`test_reid_lib.py`](../../notebooks/test_reid_lib.py).

**No real person's data was used.** 200 synthetic users and 5,000 synthetic residents per
city were placed around the cities' real OpenStreetMap places, which serve only as a density
proxy. Each user then produced 28 days of check-ins.

![Home re-identification vs error, by mechanism and city](images/reid-tradeoff.png)

## Results (home re-identification against the whole population)

| Mechanism (matched mean error) | ~100 m | ~500 m | ~1 km | "Nearby" search overlap |
|---|---|---|---|---|
| **Grid (GeoVault)** | 80–97 % | **20–44 %** | 13–20 % | 0.95 / **0.80** / 0.65 |
| Laplace, fixed noise per place | 75–94 % | 20–46 % | 12–26 % | 0.96 / 0.81 / 0.66 |
| Laplace, **fresh** noise per release | 100 % | 87–99 % | **72–87 %** | 0.96 / 0.81 / 0.67 |
| k-anonymity (k = 10 / 50 / 200) | 3–9 % / 0–3 % / 0 % (cells 0.5–3.6 km) | | | 0.47–0.66 / 0.21–0.41 / 0.04–0.12 |

Ranges span the three cities.

## Conclusions

1. **Fresh noise is defeated by averaging.** A month of noisy night-time points gives the
   home back to within **4–49 m**. This is direct evidence for GeoVault's choice of a
   *deterministic* grid ([location-precision.md](location-precision.md)).
2. **The grid matches fixed-noise Laplace** at equal utility. Both resist repeated release.
3. **The default share precision moved from 100 m to 500 m**: re-identification drops 2–4×,
   and "nearby" search overlap stays at 0.80 (`app/schemas/favourites.py`, migration 0012).
4. **k-anonymity** protects most but makes the app close to useless at k ≥ 50.
5. **Auxiliary knowledge is the real threat.** An attacker who already knows a small set of
   candidates' homes *and* workplaces links ~100 % of traces under every mechanism except a
   large k. GeoVault shares places, not traces, but **giving one person both your home and
   your workplace is the same risk in miniature**. It is recorded as risk R-26, treated with a
   UI warning.

## Reproduce

```powershell
docker build -f notebooks/Dockerfile -t geovault-notebook .
docker run --rm -v "${PWD}:/work" -w /work/notebooks geovault-notebook jupyter nbconvert --to notebook --execute --inplace reidentification.ipynb
docker run --rm -v "${PWD}:/work:ro" -w /work/notebooks geovault-notebook pytest -q test_reid_lib.py
```

The run is seeded, so a rerun gives identical numbers. Limitations (synthetic population,
regular routines, simple attackers, 60–70 users per city) are listed at the end of the
notebook.
