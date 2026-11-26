"""SQLite layout shared by the pipeline (writer), the API (reader) and the tests.

domains: one row per registered domain with enough linking domains.
  domain           TEXT  "example.com" (normal order, lower case, punycode)
  hc_pos           INT   harmonic-centrality position, 1 = most central domain on the web
  pr_pos           INT   PageRank position
  linking_domains  INT   unique domains linking to it
  hosts            INT   number of hosts (subdomains) Common Crawl saw on it
meta: key/value strings - release, built_at, total_domains, max_linking, stored_domains, crawls
"""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE domains (
    domain          TEXT PRIMARY KEY,
    hc_pos          INTEGER NOT NULL,
    pr_pos          INTEGER NOT NULL,
    linking_domains INTEGER NOT NULL,
    hosts           INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
"""


def create(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA page_size=4096;")
    conn.executescript(SCHEMA)
    return conn


def open_readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro&immutable=1", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def read_meta(conn: sqlite3.Connection) -> dict:
    return {row[0]: row[1] for row in conn.execute("SELECT key, value FROM meta")}


def lookup(conn: sqlite3.Connection, domain: str):
    return conn.execute(
        "SELECT domain, hc_pos, pr_pos, linking_domains, hosts FROM domains WHERE domain = ?", (domain,)
    ).fetchone()
