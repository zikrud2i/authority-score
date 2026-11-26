"""D2i Domain Score / Page Score formulas.

The database stores only raw Common Crawl values (harmonic-centrality position and
linking-domain count). Scores are computed here at request time, so tuning config.yaml
only needs an API restart, not a database rebuild.

Works on plain numbers (API) and on numpy arrays (calibrate.py).
"""
import numpy as np

# Default calibration curve (raw 0-1 -> score). See config.yaml.
DEFAULT_CURVE = [[0.0, 0.0], [1.0, 100.0]]


def raw_strength(hc_pos, linking_domains, *, total_domains: int, max_linking: int,
                 w_rank: float, w_links: float):
    """0-1 link strength: weighted mix of log-scaled centrality rank and linking-domain count."""
    hc_pos = np.maximum(np.asarray(hc_pos, dtype=np.float64), 1.0)
    linking = np.maximum(np.asarray(linking_domains, dtype=np.float64), 0.0)

    s_rank = 1.0 - np.log10(hc_pos) / np.log10(max(total_domains, 2))
    s_links = np.log10(1.0 + linking) / np.log10(1.0 + max(max_linking, 1))
    return np.clip((w_rank * s_rank + w_links * s_links) / (w_rank + w_links), 0.0, 1.0)


def domain_score(hc_pos, linking_domains, *, total_domains: int, max_linking: int,
                 w_rank: float, w_links: float, curve=None):
    """1-100 score. The monotonic calibration curve only stretches the scale; it never changes the order of sites."""
    raw = raw_strength(hc_pos, linking_domains, total_domains=total_domains, max_linking=max_linking,
                       w_rank=w_rank, w_links=w_links)
    knots = np.asarray(curve or DEFAULT_CURVE, dtype=np.float64)
    score = np.clip(np.rint(np.interp(raw, knots[:, 0], knots[:, 1])), 1, 100).astype(np.int64)
    return int(score) if score.ndim == 0 else score


def page_score(domain_score_value: int, path_depth: int, depth_factors: list[float]) -> int:
    """Estimate for one URL: the homepage gets the domain score, deeper pages progressively less."""
    factor = depth_factors[min(max(path_depth, 0), len(depth_factors) - 1)]
    return max(1, int(round(domain_score_value * factor)))
