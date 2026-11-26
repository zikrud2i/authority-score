"""Check how the score formula spreads across real domains, and try new weights.

    python -m pipeline.calibrate
    python -m pipeline.calibrate --w-rank 0.7 --w-links 0.3
    python -m pipeline.calibrate --linear          # ignore the curve: score = 100 * raw
    python -m pipeline.calibrate --anchors bbc.co.uk,shopify.com

Prints the score distribution over a 1% sample of stored domains, how many fall in each
band shown on the website (1-20 Low, 21-40 Average, 41-60 Good, 61-100 Strong), and the
raw strength and score of well-known anchor domains. Use the raw values to place the
knots of score.curve in config.yaml. Scores are computed at request time, so applying
new settings only needs an API restart - no rebuild.
"""
import argparse

import numpy as np

import scoredb
import scoring
from common import load_config, resolve

ANCHORS = [
    "google.com", "facebook.com", "wikipedia.org", "wordpress.org", "github.com", "shopify.com",
    "nytimes.com", "w3.org", "bbc.co.uk", "ahrefs.com", "moz.com", "deque.com", "levelaccess.com",
    "d2itechnology.com", "d2itechnology.in",
]
BANDS = [(1, 20, "Low"), (21, 40, "Average"), (41, 60, "Good"), (61, 100, "Strong")]


def main() -> None:
    cfg = load_config()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--w-rank", type=float, default=cfg["score"]["w_rank"])
    p.add_argument("--w-links", type=float, default=cfg["score"]["w_links"])
    p.add_argument("--linear", action="store_true", help="ignore score.curve (score = 100 * raw)")
    p.add_argument("--anchors", help="extra comma-separated domains to show")
    p.add_argument("--db", default=cfg["db_path"])
    args = p.parse_args()

    conn = scoredb.open_readonly(resolve(args.db))
    meta = scoredb.read_meta(conn)
    base = dict(total_domains=int(meta["total_domains"]), max_linking=int(meta["max_linking"]),
                w_rank=args.w_rank, w_links=args.w_links)
    curve = None if args.linear else cfg["score"].get("curve")
    print(f"Release {meta['release']}: {int(meta['stored_domains']):,} stored of {int(meta['total_domains']):,} domains")
    print(f"Weights: w_rank={args.w_rank} w_links={args.w_links}  curve={'linear' if curve is None else curve}\n")

    rows = np.array(conn.execute("SELECT hc_pos, linking_domains FROM domains WHERE hc_pos % 100 = 0").fetchall())
    scores = scoring.domain_score(rows[:, 0], rows[:, 1], curve=curve, **base)
    print(f"Sample of {len(scores):,} stored domains")
    print("  percentiles  " + "  ".join(f"p{q}={int(np.percentile(scores, q))}" for q in (10, 25, 50, 75, 90, 99, 99.9)))
    for lo, hi, name in BANDS:
        share = ((scores >= lo) & (scores <= hi)).mean() * 100
        print(f"  {name:<8} {lo:>3}-{hi:<3} {share:6.2f}%  {'#' * int(round(share / 2))}")

    print("\nAnchors (domain: score | raw | link rank | linking domains)")
    extra = [a.strip() for a in (args.anchors or "").split(",") if a.strip()]
    for domain in dict.fromkeys(ANCHORS + extra):
        row = scoredb.lookup(conn, domain)
        if row is None:
            print(f"  {domain:<22} not stored (fewer than the minimum linking domains)")
            continue
        raw = float(scoring.raw_strength(row["hc_pos"], row["linking_domains"], **base))
        s = scoring.domain_score(row["hc_pos"], row["linking_domains"], curve=curve, **base)
        print(f"  {domain:<22} {s:>3} | {raw:.3f} | #{row['hc_pos']:,} | {row['linking_domains']:,}")


if __name__ == "__main__":
    main()
