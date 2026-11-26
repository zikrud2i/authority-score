import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scoredb  # noqa: E402

API_KEY = "test-key"


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("db") / "scores.db"
    conn = scoredb.create(path)
    conn.executemany("INSERT INTO domains VALUES (?, ?, ?, ?, ?)", [
        ("example.co.uk", 50_000, 60_000, 1_200, 4),
        ("google.com", 3, 2, 9_000_000, 18_534),
        ("tiny.org", 90_000_000, 95_000_000, 2, 1),
    ])
    conn.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("release", "cc-main-test"), ("crawls", "CC-MAIN-1,CC-MAIN-2"), ("built_at", "2026-11-26T00:00:00+00:00"),
        ("total_domains", "145593231"), ("max_linking", "9000000"), ("stored_domains", "3"),
    ])
    conn.commit()
    conn.close()
    return path


@pytest.fixture()
def client(fixture_db, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("D2I_SCORE_DB", str(fixture_db))
    monkeypatch.setenv("D2I_SCORE_API_KEY", API_KEY)
    import api.main
    importlib.reload(api.main)
    return TestClient(api.main.app)
