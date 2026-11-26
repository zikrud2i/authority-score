from conftest import API_KEY

H = {"X-D2i-Key": API_KEY}


def test_health_is_public(client):
    r = client.get("/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["release"] == "cc-main-test"
    assert body["total_domains"] == 145593231
    assert body["crawls"] == ["CC-MAIN-1", "CC-MAIN-2"]


def test_score_requires_key(client):
    assert client.get("/v1/score", params={"url": "google.com"}).status_code == 401
    assert client.get("/v1/score", params={"url": "google.com"}, headers={"X-D2i-Key": "wrong"}).status_code == 401


def test_found_domain(client):
    r = client.get("/v1/score", params={"url": "https://www.example.co.uk/blog/post"}, headers=H)
    assert r.status_code == 200
    b = r.json()
    assert b["found"] is True
    assert b["domain"] == "example.co.uk"
    assert b["path_depth"] == 2
    assert 1 <= b["page_score"] < b["domain_score"] <= 100
    assert b["linking_domains"] == 1200 and b["hc_pos"] == 50000


def test_homepage_page_score_equals_domain_score(client):
    b = client.get("/v1/score", params={"url": "google.com"}, headers=H).json()
    assert b["page_score"] == b["domain_score"] >= 95


def test_not_found(client):
    b = client.get("/v1/score", params={"url": "brand-new-site-xyz.com"}, headers=H).json()
    assert b["found"] is False
    assert "domain_score" not in b


def test_invalid_url(client):
    assert client.get("/v1/score", params={"url": "not a url"}, headers=H).status_code == 400
