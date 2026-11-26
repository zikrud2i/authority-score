import numpy as np

import scoring

CURVE = [[0.0, 0], [0.3, 30], [0.5, 60], [0.65, 84], [0.75, 92], [0.85, 96], [1.0, 100]]
P = dict(total_domains=145_593_231, max_linking=9_000_000, w_rank=0.6, w_links=0.4, curve=CURVE)


def test_curve_keeps_low_end_and_is_monotonic():
    raw = np.linspace(0, 1, 501)
    knots = np.array(CURVE)
    mapped = np.interp(raw, knots[:, 0], knots[:, 1])
    assert np.all(np.diff(mapped) >= 0)
    assert scoring.domain_score(10_000_000, 3, **P) == scoring.domain_score(10_000_000, 3, **{**P, "curve": None})


def test_linear_without_curve():
    raw = float(scoring.raw_strength(1_000, 50_000, **{k: v for k, v in P.items() if k != "curve"}))
    assert scoring.domain_score(1_000, 50_000, **{**P, "curve": None}) == round(raw * 100)


def test_top_domain_near_100():
    assert scoring.domain_score(1, 9_000_000, **P) == 100


def test_range_and_monotonic():
    ranks = np.array([1, 10, 1_000, 100_000, 10_000_000, 145_593_231])
    links = np.array([9_000_000, 1_000_000, 50_000, 500, 5, 0])
    s = scoring.domain_score(ranks, links, **P)
    assert s.min() >= 1 and s.max() <= 100
    assert list(s) == sorted(s, reverse=True)


def test_scalar_returns_int():
    assert isinstance(scoring.domain_score(50_000, 1_200, **P), int)


def test_page_score_depth():
    f = [1.0, 0.85, 0.75, 0.65]
    assert scoring.page_score(80, 0, f) == 80
    assert scoring.page_score(80, 1, f) == 68
    assert scoring.page_score(80, 9, f) == 52
    assert scoring.page_score(1, 5, f) == 1
