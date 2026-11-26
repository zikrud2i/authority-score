"""Download the domain-level Common Crawl web graph for one release.

    python -m pipeline.download              # release from config.yaml ("auto" = newest)
    python -m pipeline.download --release cc-main-2026-sep-oct-nov

Downloads three files into data/<release>/ (about 10 GB in total):
  *-domain-vertices.txt.gz   id <TAB> reversed domain <TAB> num hosts
  *-domain-edges.txt.gz      from_id <TAB> to_id
  *-domain-ranks.txt.gz      harmonic centrality + PageRank per domain

Resumable: re-running continues partial files. Common Crawl throttles busy clients
with "SlowDown" (HTTP 503), so every request retries with exponential backoff.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

from common import load_config, resolve

GRAPHINFO_URL = "https://index.commoncrawl.org/graphinfo.json"
BASE_URL = "https://data.commoncrawl.org/projects/hyperlinkgraph/{release}/domain/{release}-domain-{part}.txt.gz"
PARTS = ("vertices", "edges", "ranks")
USER_AGENT = "d2i-authority-score/1.0 (Common Crawl web graph download)"
CHUNK = 8 * 1024 * 1024


def latest_release() -> dict:
    resp = _request("GET", GRAPHINFO_URL)
    return resp.json()[0]


def release_info(release: str) -> dict:
    for item in _request("GET", GRAPHINFO_URL).json():
        if item["id"] == release:
            return item
    raise SystemExit(f"Release {release!r} not found in {GRAPHINFO_URL}")


def _request(method: str, url: str, **kwargs) -> requests.Response:
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    delay = 5
    for attempt in range(1, 11):
        try:
            resp = requests.request(method, url, headers=headers, timeout=60, **kwargs)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
            resp.raise_for_status()
            return resp
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            status = getattr(exc.response, "status_code", None) if isinstance(exc, requests.HTTPError) else None
            if status is not None and status < 500 and status != 429:
                raise
            print(f"  {exc} - retry {attempt}/10 in {delay}s", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 300)
    raise SystemExit(f"Giving up on {url}")


def download(url: str, dest: Path) -> None:
    total = int(_request("HEAD", url).headers["Content-Length"])
    have = dest.stat().st_size if dest.exists() else 0
    if have == total:
        print(f"  {dest.name}: already complete ({total / 2**30:.2f} GiB)")
        return
    if have > total:
        dest.unlink()
        have = 0

    started = time.time()
    while have < total:
        try:
            resp = _request("GET", url, headers={"Range": f"bytes={have}-"}, stream=True)
            with open(dest, "ab") as fh:
                for block in resp.iter_content(CHUNK):
                    fh.write(block)
                    have += len(block)
                    pct = have / total * 100
                    rate = have / max(1, time.time() - started) / 2**20
                    print(f"\r  {dest.name}: {pct:5.1f}% of {total / 2**30:.2f} GiB  ({rate:.1f} MiB/s)", end="", flush=True)
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
            print(f"\n  stream interrupted ({exc}); resuming from byte {have}", flush=True)
            time.sleep(10)
    print()
    if dest.stat().st_size != total:
        raise SystemExit(f"{dest.name}: size mismatch ({dest.stat().st_size} != {total})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", help="override config.yaml release")
    args = parser.parse_args()

    cfg = load_config()
    release = args.release or cfg["release"]
    info = latest_release() if release == "auto" else release_info(release)
    release = info["id"]

    out_dir = resolve(cfg["data_dir"]) / release
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "graphinfo.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    print(f"Release {release}: {info['stats']['domain']['nodes']:,} domains, {info['stats']['domain']['arcs']:,} links")
    for part in PARTS:
        download(BASE_URL.format(release=release, part=part), out_dir / f"{release}-domain-{part}.txt.gz")
    print(f"Done. Files in {out_dir}")


if __name__ == "__main__":
    sys.exit(main())
