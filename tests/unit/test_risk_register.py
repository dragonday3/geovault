"""The risk register is hand-edited data: keep it internally consistent."""

import csv
from pathlib import Path

REGISTER = Path(__file__).resolve().parents[2] / "docs" / "privacy" / "risk-register.csv"


def _band(score: int) -> str:
    return "Critical" if score >= 20 else "High" if score >= 10 else "Medium" if score >= 5 else "Low"


def _rows():
    with REGISTER.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_scores_and_ratings_are_consistent():
    rows = _rows()
    assert rows
    for r in rows:
        for prefix in ("", "residual_"):
            lk, im = int(r[f"{prefix}likelihood"]), int(r[f"{prefix}impact"])
            assert 1 <= lk <= 5 and 1 <= im <= 5, r["id"]
            score = int(r["inherent_score" if not prefix else "residual_score"])
            assert score == lk * im, r["id"]
            assert r["inherent_rating" if not prefix else "residual_rating"] == _band(score), r["id"]


def test_ids_unique_and_every_row_complete():
    rows = _rows()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))
    for r in rows:
        assert r["status"] in {"Open", "Accepted", "Closed"}, r["id"]
        assert r["title"] and r["treatment"] and r["owner"] and r["reference"], r["id"]
        if r["status"] == "Open":
            assert r["target"] not in ("", "-"), f"{r['id']}: open risks need a target"
