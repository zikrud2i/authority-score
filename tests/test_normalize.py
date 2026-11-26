import pytest

from api.normalize import parse


@pytest.mark.parametrize("raw, domain, depth", [
    ("example.com", "example.com", 0),
    ("https://www.Example.com/", "example.com", 0),
    ("http://blog.example.co.uk/a/b/c?x=1", "example.co.uk", 3),
    ("example.com/blog/", "example.com", 1),
    ("bücher.de", "xn--bcher-kva.de", 0),
    ("  shop.example.org/products/item  ", "example.org", 2),
])
def test_valid(raw, domain, depth):
    t = parse(raw)
    assert t is not None
    assert t.domain == domain
    assert t.path_depth == depth


@pytest.mark.parametrize("raw", ["", "   ", "not a url", "localhost", "http://192.168.1.1/", "ftp://example.com", "javascript:alert(1)", "co.uk", "x" * 3000])
def test_invalid(raw):
    assert parse(raw) is None
