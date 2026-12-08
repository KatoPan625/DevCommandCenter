"""v2 A1-A4: repo key/github/vercel_linked, slug parsing, meta persistence."""
import json
import os
import re

import pytest

from app import gitrepos, meta
from tests.conftest import cp, git_path


# ---- A2: slug parsing ----

@pytest.mark.parametrize("url", [
    "https://github.com/o/r.git",
    "https://github.com/o/r",
    "https://github.com/o/r/",
    "git@github.com:o/r.git",
    "git@github.com:o/r",
    "ssh://git@github.com/o/r.git",
    "https://user:tok@github.com/o/r",
    "https://tok@github.com/o/r.git",
    "HTTPS://GitHub.com/o/r.git",
    "https://github.com/o/r.git\n",
])
def test_slug_github(url):
    assert gitrepos.github_slug(url) == "o/r"


def test_slug_keeps_dots_and_dashes():
    assert gitrepos.github_slug("https://github.com/my-org/my.repo_x.git") == "my-org/my.repo_x"


@pytest.mark.parametrize("url", [
    "https://gitlab.com/o/r.git",
    "git@gitlab.com:o/r.git",
    "https://bitbucket.org/o/r",
    "https://github.com.evil.com/o/r.git",
    "https://evilgithub.com/o/r.git",
    "https://evil.com/github.com/o/r.git",
    "https://github.com@evil.com/o/r.git",
    "git@github.com.evil.com:o/r.git",
    "http://github.com/o/r.git",          # not https
    "https://github.com/o",
    "https://github.com/o/r/extra",
    "https://github.com/o/r?x=1",
    "D:/local/repo",
    "",
])
def test_slug_not_github(url):
    assert gitrepos.github_slug(url) is None


def test_repo_key_is_16_hex_and_stable(tmp_path):
    k = gitrepos.repo_key(str(tmp_path))
    assert re.fullmatch(r"[0-9a-f]{16}", k)
    assert gitrepos.repo_key(str(tmp_path).upper()) == k  # normcase on Windows


# ---- A1: /api/repos fields, no raw remote URL ----

SECRET_URL = "https://alice:ghp_SECRET123@github.com/o/alpha.git"


@pytest.fixture
def repos(tmp_path):
    r = tmp_path / "roots"
    (r / "alpha" / ".git").mkdir(parents=True)
    (r / "beta" / ".git").mkdir(parents=True)
    (r / "beta" / ".vercel").mkdir()
    (r / "beta" / ".vercel" / "project.json").write_text('{"projectName": "beta-web"}')
    (r / "gamma" / ".git").mkdir(parents=True)
    (r / "gamma" / ".vercel").mkdir()  # dir without project.json -> not linked
    return r


def _handler(args):
    name = os.path.basename(git_path(args))
    if "status" in args:
        return cp("# branch.oid abc\n# branch.head main\n")
    if "log" in args:
        return cp("abc1234\x1fsubj\x1f2026-12-01T10:00:00+07:00\n")
    if "remote" in args:
        return {"alpha": cp(SECRET_URL + "\n"), "beta": cp("git@gitlab.com:o/beta.git\n"),
                "gamma": cp("", "error: No such remote 'origin'", 2)}[name]
    return cp()


@pytest.mark.parametrize("route", ["get", "post"])
def test_api_repos_v2_fields(client, repos, fake_run, route):
    fake_run.handler = _handler
    r = client.get("/api/repos") if route == "get" else client.post("/api/repos/fetch")
    assert r.status_code == 200
    by = {x["name"]: x for x in r.json()}
    for name, x in by.items():
        assert x["key"] == gitrepos.repo_key(x["path"])
        assert re.fullmatch(r"[0-9a-f]{16}", x["key"])
    assert by["alpha"]["github"] == "o/alpha"
    assert by["beta"]["github"] is None
    assert by["gamma"]["github"] is None and by["gamma"]["error"] is None  # no origin is not an error
    assert (by["alpha"]["vercel_linked"], by["beta"]["vercel_linked"], by["gamma"]["vercel_linked"]) == \
        (False, True, False)
    assert "SECRET" not in r.text and "alice" not in r.text and "gitlab" not in r.text
    assert any(c["args"][-3:] == ["remote", "get-url", "origin"] for c in fake_run.calls)


# ---- A3: meta ----

@pytest.fixture
def meta_path(tmp_path, monkeypatch):
    p = tmp_path / "data" / "meta.json"
    monkeypatch.setattr(meta, "PATH", p)
    return p


def _key(repos, name="alpha"):
    return gitrepos.repo_key(str(repos / name))


FULL = {"pinned": True, "tags": ["web", "client"],
        "links": [{"title": "Prod", "url": "https://example.com/x"}],
        "note": "line1\nline2", "todos": [{"id": "t-1_a", "text": "ship", "done": False}]}


def test_meta_empty_when_missing(client, meta_path):
    r = client.get("/api/meta")
    assert r.status_code == 200 and r.json() == {}


def test_meta_put_persists_and_get_returns(client, repos, meta_path):
    k = _key(repos)
    r = client.put(f"/api/meta/{k}", json=FULL)
    assert r.status_code == 200 and r.json() == FULL
    assert json.loads(meta_path.read_text(encoding="utf-8")) == {k: FULL}
    assert client.get("/api/meta").json() == {k: FULL}
    assert not meta_path.with_name("meta.json.tmp").exists()


def test_meta_defaults_and_second_key_kept(client, repos, meta_path):
    k1, k2 = _key(repos, "alpha"), _key(repos, "beta")
    client.put(f"/api/meta/{k1}", json=FULL)
    r = client.put(f"/api/meta/{k2}", json={})
    assert r.json() == {"pinned": False, "tags": [], "links": [], "note": "", "todos": []}
    assert set(client.get("/api/meta").json()) == {k1, k2}


def test_meta_overwrite(client, repos, meta_path):
    k = _key(repos)
    client.put(f"/api/meta/{k}", json=FULL)
    client.put(f"/api/meta/{k}", json={"note": "new"})
    assert client.get("/api/meta").json()[k]["note"] == "new"
    assert client.get("/api/meta").json()[k]["pinned"] is False


def test_meta_unicode_roundtrip(client, repos, meta_path):
    k = _key(repos)
    client.put(f"/api/meta/{k}", json={"note": "Ghi chú tiếng Việt"})
    assert client.get("/api/meta").json()[k]["note"] == "Ghi chú tiếng Việt"


@pytest.mark.parametrize("key", ["0123456789abcdef", "nothex", "../../etc"])
def test_meta_unknown_key_404(client, repos, meta_path, key):
    r = client.put(f"/api/meta/{key}", json=FULL)
    assert r.status_code == 404
    assert not meta_path.exists()


def test_meta_requires_token(anon, repos, meta_path):
    assert anon.get("/api/meta").status_code == 403
    assert anon.put(f"/api/meta/{_key(repos)}", json=FULL).status_code == 403
    assert not meta_path.exists()


BAD = [
    {"tags": ["x"] * 21},
    {"tags": [""]},
    {"tags": ["x" * 33]},
    {"links": [{"title": "a", "url": "https://e.com"}] * 21},
    {"links": [{"title": "a" * 101, "url": "https://e.com"}]},
    {"links": [{"title": "a", "url": "https://e.com/" + "a" * 2000}]},
    {"links": [{"title": "a", "url": "javascript:alert(1)"}]},
    {"links": [{"title": "a", "url": "JavaScript:alert(1)"}]},
    {"links": [{"title": "a", "url": " javascript:alert(1)"}]},
    {"links": [{"title": "a", "url": "data:text/html,x"}]},
    {"links": [{"title": "a", "url": "file:///C:/x"}]},
    {"links": [{"title": "a", "url": "example.com"}]},
    {"links": [{"title": "a", "url": "https://"}]},
    {"note": "x" * 20001},
    {"todos": [{"id": f"t{i}", "text": "x"} for i in range(201)]},
    {"todos": [{"id": "t", "text": ""}]},
    {"todos": [{"id": "t", "text": "x" * 501}]},
    {"todos": [{"id": "", "text": "x"}]},
    {"todos": [{"id": "a" * 41, "text": "x"}]},
    {"todos": [{"id": "a b", "text": "x"}]},
    {"todos": [{"id": "a/../b", "text": "x"}]},
    {"pinned": "maybe"},
    {"tags": "web"},
]


@pytest.mark.parametrize("body", BAD)
def test_meta_validation_422(client, repos, meta_path, body):
    r = client.put(f"/api/meta/{_key(repos)}", json=body)
    assert r.status_code == 422
    assert not meta_path.exists()


def test_meta_limits_at_boundary_ok(client, repos, meta_path):
    body = {"tags": ["x" * 32] * 20,
            "links": [{"title": "a" * 100, "url": "http://e.com/" + "a" * (2000 - 13)}] * 20,
            "note": "x" * 20000,
            "todos": [{"id": f"{i}".zfill(40), "text": "x" * 500, "done": True} for i in range(200)]}
    r = client.put(f"/api/meta/{_key(repos)}", json=body)
    assert r.status_code == 200, r.text


# ---- A4: corrupt file ----

def _bad_files(meta_path):
    return list(meta_path.parent.glob("meta.json.bad-*"))


@pytest.mark.parametrize("content", ["{not json", "[1, 2]", "", "null"])
def test_meta_corrupt_file_starts_empty_keeps_bad(client, repos, meta_path, content):
    meta_path.parent.mkdir(parents=True)
    meta_path.write_text(content, encoding="utf-8")
    assert client.get("/api/meta").json() == {}
    [bad] = _bad_files(meta_path)
    assert re.fullmatch(r"meta\.json\.bad-\d{8}-\d{6}", bad.name)
    assert bad.read_text(encoding="utf-8") == content
    k = _key(repos)
    assert client.put(f"/api/meta/{k}", json=FULL).status_code == 200
    assert client.get("/api/meta").json() == {k: FULL}


def test_meta_corrupt_on_put_keeps_bad(client, repos, meta_path):
    meta_path.parent.mkdir(parents=True)
    meta_path.write_bytes(b"\xff\xfe garbage")
    k = _key(repos)
    assert client.put(f"/api/meta/{k}", json=FULL).status_code == 200
    [bad] = _bad_files(meta_path)
    assert bad.read_bytes() == b"\xff\xfe garbage"
    assert client.get("/api/meta").json() == {k: FULL}


def test_meta_invalid_entries_skipped(client, repos, meta_path):
    k = _key(repos)
    meta_path.parent.mkdir(parents=True)
    meta_path.write_text(json.dumps({k: FULL, "a": {"tags": "notalist"}, "b": [1], "c": {"links": [
        {"title": "x", "url": "javascript:alert(1)"}]}}), encoding="utf-8")
    assert client.get("/api/meta").json() == {k: FULL}
    assert not _bad_files(meta_path)  # a bad entry is not a corrupt file


def test_meta_write_error_503_and_tmp_removed(client, repos, meta_path, monkeypatch):
    def fail(src, dst):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(meta.os, "replace", fail)
    r = client.put(f"/api/meta/{_key(repos)}", json=FULL)
    assert r.status_code == 503 and "Access is denied" in r.json()["detail"]
    assert not meta_path.with_name("meta.json.tmp").exists() and not meta_path.exists()
