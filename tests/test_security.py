"""Criteria 1, 2, 3, 13."""
from pathlib import Path

import pytest

from app.main import TOKEN

ROOT = Path(__file__).resolve().parent.parent


# 1
@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "127.0.0.1", "localhost"])
def test_allowed_hosts(client, host):
    r = client.get("/", headers={"host": host})
    assert r.status_code == 200


@pytest.mark.parametrize("host", ["evil.com", "testserver", "evil.com:8765", "127.0.0.1.evil.com"])
def test_bad_host_rejected(client, host):
    r = client.get("/", headers={"host": host})
    assert r.status_code == 400
    assert "Invalid host header" in r.text


def test_bad_host_rejected_on_api_too(client):
    assert client.get("/api/scripts", headers={"host": "evil.com"}).status_code == 400


def test_uvicorn_binds_loopback_only():
    src = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert 'host="127.0.0.1"' in src
    assert "0.0.0.0" not in src


# 2
def test_index_injects_token(anon):
    r = anon.get("/")
    assert r.status_code == 200
    assert TOKEN in r.text
    assert "__DCC_TOKEN__" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_security_headers(anon):
    r = anon.get("/")
    assert r.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in r.headers.get("content-security-policy", "")


# 3
POSTS = ["/api/repos/fetch", "/api/open", "/api/docker/abc/start", "/api/scripts/git-version/run"]


@pytest.mark.parametrize("url", POSTS)
def test_post_without_token_403(anon, url):
    r = anon.post(url, json={"path": "x", "app": "explorer"})
    assert r.status_code == 403
    assert r.json() == {"detail": "invalid token"}


@pytest.mark.parametrize("url", POSTS)
def test_post_wrong_token_403(client, url):
    r = client.post(url, headers={"X-DCC-Token": TOKEN + "x"}, json={})
    assert r.status_code == 403
    assert "detail" in r.json()


def test_post_unknown_route_without_token_403(anon):
    assert anon.post("/nope").status_code == 403


@pytest.mark.parametrize("url", ["/api/system", "/api/ports", "/api/repos", "/api/docker",
                                 "/api/docker/abc/logs", "/api/scripts"])
def test_get_api_without_token_403(anon, url):
    r = anon.get(url)
    assert r.status_code == 403
    assert "detail" in r.json()


def test_get_api_wrong_token_403(anon):
    assert anon.get("/api/system", headers={"X-DCC-Token": "nope"}).status_code == 403


def test_index_and_static_open_without_token(anon):
    assert anon.get("/").status_code == 200
    assert anon.get("/static/app.js").status_code == 200


def test_correct_token_reaches_handler(client, auth):
    # unknown script id -> handler raises 404 (not middleware 403)
    r = client.post("/api/scripts/does-not-exist/run", headers=auth)
    assert r.status_code == 404
    assert r.json() == {"detail": "unknown script id"}


# 13
def test_no_shell_true_in_app():
    for f in (ROOT / "app").glob("*.py"):
        text = f.read_text(encoding="utf-8").replace(" ", "")
        assert "shell=True" not in text, f.name
