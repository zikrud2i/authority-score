# D2i Authority Score

D2i's own Domain Authority / Page Authority data for the **DA PA Checker** on d2itechnology.com.
It needs no paid SEO API: scores are computed from the free, open
[Common Crawl web graph](https://commoncrawl.org/web-graphs).

| Metric | How it's calculated |
|---|---|
| **D2i Domain Score** (1-100) | Harmonic-centrality position + number of unique linking domains, log-scaled (`scoring.py`) |
| **D2i Page Score** (1-100) | Estimate: the Domain Score adjusted for URL depth (homepage = Domain Score) |
| Linking domains | Unique domains linking to the domain in the Common Crawl domain graph |
| Global link rank | Harmonic-centrality position among all domains in the release |

It can't provide spam scores, total backlink counts or true page-level link data, because
Common Crawl doesn't publish them.

```
pipeline/download.py    download a release (3 files, ~10 GB)
pipeline/build_db.py    count linking domains, join with ranks, write data/scores.db
pipeline/calibrate.py   check the score distribution and try new weights
api/main.py             FastAPI service the website calls
scoring.py              the score formula (used by the API and calibrate.py)
scoredb.py              SQLite layout
config.yaml             release, paths, score weights, page-depth factors
```

## 1. Set up (build machine)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/macOS: .venv/bin/python
```

The build is designed for an 8 GB RAM machine. It needs about 15 GB of free disk for downloads and working
files; the finished `scores.db` is about 2.2 GB.

## 2. Build the scores

```bash
python -m pipeline.download        # newest release (config.yaml: release: auto), resumable
python -m pipeline.build_db        # ~15 minutes on an 8-thread / 8 GB laptop; writes data/scores.db atomically
python -m pipeline.calibrate       # check the distribution and anchor domains
```

Quick trial on part of the data: `python -m pipeline.build_db --limit-edges 20000000 --db data/trial.db`

`build_db` keeps `data/<release>/linking_domains.npy`, so re-running it skips the slowest step.
Pass `--force` to recount.

### Tuning the score

Scores are computed when the API answers a request, from the raw values stored in the DB. The formula has two parts:

1. A 0–1 **raw strength**: a weighted mix (`w_rank`, `w_links`) of the log-scaled centrality rank and the
   log-scaled linking-domain count.
2. A monotonic **calibration curve** (`score.curve`) that maps raw strength to 1–100. It stretches the top so major sites
   land in the 90s, while the median domain stays around 8. It never changes which of two sites scores higher.

```bash
python -m pipeline.calibrate                          # distribution + anchors with the current config
python -m pipeline.calibrate --w-rank 0.7 --w-links 0.3
python -m pipeline.calibrate --linear                 # see raw values without the curve
```

`calibrate` prints each anchor domain's raw value, which you can use to place the curve's knots. When the distribution and
the anchors look right, edit `config.yaml` and restart the API. No rebuild is needed.

Results for `cc-main-2026-sep-oct-nov`, with the shipped config (59.6M scored domains, median 8):
google.com 99, wikipedia.org 96, github.com 95, w3.org 93, bbc.co.uk 92, ahrefs.com 86, moz.com 82, deque.com 70,
levelaccess.com 61, d2itechnology.com 28.

## 3. Run the API

```bash
# .env (not committed):  D2I_SCORE_API_KEY=<long random string>
python -c "import secrets; print(secrets.token_urlsafe(32))"

# local
set -a; . ./.env; set +a
.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# server (Docker)
docker compose up -d --build       # serves ./data/scores.db on 127.0.0.1:8000
```

Put nginx or Caddy with HTTPS in front of port 8000 on the server.
Step-by-step for a free Oracle Cloud VM: [docs/deploy-oracle.md](docs/deploy-oracle.md).

| Endpoint | Auth | Returns |
|---|---|---|
| `GET /v1/score?url=example.com/blog/` | header `X-D2i-Key` | `domain, found, domain_score, page_score, linking_domains, hc_pos, total_domains, path_depth, release` |
| `GET /v1/health` | none | `release, built_at, total_domains, stored_domains` |

## 4. Connect WordPress

Either in `wp-config.php`:

```php
define('D2I_SCORE_API_URL', 'https://scores.your-domain.com');
define('D2I_SCORE_API_KEY', '<same value as D2I_SCORE_API_KEY>');
```

or in **Settings → DA PA Checker**. That page also shows the service status, the data release, and a test lookup.

## 5. Refresh (monthly or quarterly)

Common Crawl publishes a new web graph roughly every month, covering the previous three months of crawls.

1. On the build machine: `python -m pipeline.download && python -m pipeline.build_db`
2. Upload `data/scores.db` to the server as `data/scores.db.new`, then run `mv data/scores.db.new data/scores.db`.
   The rename is atomic, and the API picks up the new file on the next request, so no restart is needed.
3. In WordPress: **Settings → DA PA Checker → Clear cached results**.
4. Delete old `data/cc-main-*` folders on the build machine when you no longer need them.

## Tests

```bash
.venv/Scripts/python -m pytest -q
```

## Data source

The link data comes from the Common Crawl web graph (https://commoncrawl.org/web-graphs), free to use under the
[Common Crawl terms of use](https://commoncrawl.org/terms-of-use). Credit Common Crawl wherever the scores are shown.
