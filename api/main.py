"""D2i Authority Score API.

    GET /v1/score?url=example.com/blog/   (header X-D2i-Key required)
    GET /v1/health                         (public)

Environment:
    D2I_SCORE_API_KEY   shared secret WordPress sends in X-D2i-Key (required)
    D2I_SCORE_DB        path to scores.db (default: db_path in config.yaml)
    D2I_SCORE_CONFIG    path to config.yaml (default: project root)

Run:  uvicorn api.main:app --host 127.0.0.1 --port 8000
"""
import hmac
import os
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query

import scoredb
import scoring
from api.normalize import parse
from common import load_config, resolve

_cfg = load_config(Path(os.environ["D2I_SCORE_CONFIG"]) if os.environ.get("D2I_SCORE_CONFIG") else None)
DB_PATH = Path(os.environ.get("D2I_SCORE_DB") or resolve(_cfg["db_path"]))
API_KEY = os.environ.get("D2I_SCORE_API_KEY", "")
if not API_KEY:
    raise RuntimeError("Set D2I_SCORE_API_KEY (the shared secret WordPress sends in X-D2i-Key).")

SCORE_CFG = _cfg["score"]
DEPTH_FACTORS = [float(x) for x in _cfg["page_depth_factors"]]

app = FastAPI(title="D2i Authority Score API", docs_url=None, redoc_url=None, openapi_url=None)


class _Meta:
    """meta table, re-read whenever scores.db is swapped for a new release."""
    _lock = threading.Lock()
    _mtime: float | None = None
    _data: dict = {}

    @classmethod
    def get(cls) -> dict:
        try:
            mtime = DB_PATH.stat().st_mtime
        except FileNotFoundError:
            raise HTTPException(503, "Score database not built yet.")
        with cls._lock:
            if mtime != cls._mtime:
                conn = scoredb.open_readonly(DB_PATH)
                try:
                    cls._data = scoredb.read_meta(conn)
                finally:
                    conn.close()
                cls._mtime = mtime
            return cls._data


def require_key(x_d2i_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_d2i_key.encode(), API_KEY.encode()):
        raise HTTPException(401, "Invalid or missing X-D2i-Key.")


@app.get("/v1/health")
def health():
    meta = _Meta.get()
    return {
        "status": "ok",
        "release": meta.get("release"),
        "crawls": meta.get("crawls", "").split(",") if meta.get("crawls") else [],
        "built_at": meta.get("built_at"),
        "total_domains": int(meta.get("total_domains", 0)),
        "stored_domains": int(meta.get("stored_domains", 0)),
    }


@app.get("/v1/score", dependencies=[Depends(require_key)])
def score(url: str = Query(..., max_length=2048)):
    target = parse(url)
    if target is None:
        raise HTTPException(400, "Not a valid website URL or domain.")

    meta = _Meta.get()
    total = int(meta["total_domains"])
    conn = scoredb.open_readonly(DB_PATH)  # per request: cheap, thread-safe, sees a swapped file immediately
    try:
        row = scoredb.lookup(conn, target.domain)
    finally:
        conn.close()

    result = {
        "input": url,
        "url": target.url,
        "domain": target.domain,
        "path_depth": target.path_depth,
        "found": row is not None,
        "release": meta.get("release"),
        "total_domains": total,
    }
    if row is None:
        return result

    d_score = scoring.domain_score(
        row["hc_pos"], row["linking_domains"],
        total_domains=total, max_linking=int(meta["max_linking"]),
        w_rank=float(SCORE_CFG["w_rank"]), w_links=float(SCORE_CFG["w_links"]), curve=SCORE_CFG.get("curve"),
    )
    result.update({
        "domain_score": d_score,
        "page_score": scoring.page_score(d_score, target.path_depth, DEPTH_FACTORS),
        "linking_domains": row["linking_domains"],
        "hc_pos": row["hc_pos"],
        "hosts": row["hosts"],
    })
    return result
