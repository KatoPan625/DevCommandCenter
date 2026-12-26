"""v2 A5-A6: /api/github and /api/vercel with mocked util.run (no real gh/vercel/git)."""
import json
import os

import pytest

from app import github, gitrepos, util, vercel_ctl
from tests.conftest import cp, git_path

REMOTES = {
    "alpha": "https://u:ghp_SECRET@github.com/o/alpha.git",
    "beta": "git@github.com:o/beta.git",
    "gamma": "https://gitlab.com/o/gamma.git",
}

PRS = [{"number": 7, "title": "T" * 400, "url": "https://github.com/o/alpha/pull/7", "isDraft": True,
        "author": {"login": "bob"}, "updatedAt": "2026-12-01T00:00:00Z"}]
ISSUES = [{"number": 3, "title": "bug", "url": "https://github.com/o/alpha/issues/3",
           "updatedAt": "2026-12-02T00:00:00Z"}]
RUNS = [{"workflowName": "CI", "status": "completed", "conclusion": "success", "headBranch": "main",
         "url": "https://github.com/o/alpha/actions/runs/1", "createdAt": "2026-12-03T00:00:00Z"}]

VERCEL_OUT = "Vercel CLI 65.12.1\nRetrieving project…\n" + json.dumps({
    "contextName": "me", "deployments": [
        {"id": "d1", "url": "beta-abc.vercel.app", "name": "beta-dep", "state": "READY",
         "target": "production", "createdAt": 86400000, "ready": 86400000},
        {"id": "d2", "url": "beta-def.vercel.app", "name": "beta-dep", "state": "ERROR",
         "target": None, "createdAt": 1500}]}) + "\n"


@pytest.fixture(autouse=True)
def reset_caches():
    for c in (github._cache, vercel_ctl._cache):
        c.update(t=0.0, data=None)
    yield
    for c in (github._cache, vercel_ctl._cache):
        c.update(t=0.0, data=None)


@pytest.fixture
def repos(tmp_path):
    r = tmp_path / "roots"
    for n in ("alpha", "beta", "gamma"):
        (r / n / ".git").mkdir(parents=True)
    for n in ("beta", "gamma"):
        (r / n / ".vercel").mkdir()
    (r / "beta" / ".vercel" / "project.json").write_text('{"projectName": "beta-web"}')
    (r / "gamma" / ".vercel" / "project.json").write_text('{"orgId": "x"}')  # no projectName
    return r


@pytest.fixture
def fake(monkeypatch):
    """util.run replacement whose handler sees (args, cwd). Override .gh / .vercel per test."""
    class F:
        calls = []
        missing = set()

        @staticmethod
        def gh(args):
            if args[1] == "pr":
                return cp(json.dumps(PRS))
            if args[1] == "issue":
                return cp(json.dumps(ISSUES))
            return cp(json.dumps(RUNS))

        @staticmethod
        def vercel(args, cwd):
            return cp(VERCEL_OUT)

        @staticmethod
        def auth(args):
            return cp("", "github.com\n  Logged in to github.com account bob\n  Token: gho_****")

    def run(args, cwd=None, timeout=30, env=None):
        F.calls.append({"args": args, "cwd": cwd, "timeout": timeout, "env": env})
        if args[:3] == ["gh", "auth", "status"]:
            return F.auth(args)
        if args[0] == "git":
            name = os.path.basename(git_path(args))
            if "status" in args:
                return cp("# branch.oid abc\n# branch.head main\n")
            if "log" in args:
                return cp("abc\x1fs\x1f2026-12-01T00:00:00Z\n")
            if "remote" in args:
                return cp(REMOTES[name] + "\n")
            return cp()
        if args[0] == "gh":
            return F.gh(args)
        if args[0] == "vercel":
            return F.vercel(args, cwd)
        raise AssertionError(args)

    monkeypatch.setattr(util, "run", run)
    monkeypatch.setattr(util.shutil, "which", lambda n: None if n in F.missing else f"C:/fake/{n}.exe")
    return F


def tool_calls(f, tool):
    """Per-repo calls of a tool (the one `gh auth status` pre-check is excluded)."""
    return [c for c in f.calls if c["args"][0] == tool and c["args"][:3] != ["gh", "auth", "status"]]


def auth_calls(f):
    return [c for c in f.calls if c["args"][:3] == ["gh", "auth", "status"]]


def key(repos, name):
    return gitrepos.repo_key(str(repos / name))


# ---- A5: github ----

def test_github_shape(client, repos, fake):
    r = client.get("/api/github")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {key(repos, "alpha"), key(repos, "beta")}  # gamma is gitlab
    a = d[key(repos, "alpha")]
    assert set(a) == {"slug", "prs", "prs_more", "issues", "issues_more", "ci", "error"}
    assert a["slug"] == "o/alpha" and a["error"] is None
    assert a["prs_more"] is False and a["issues_more"] is False
    assert a["prs"] == [{"number": 7, "title": "T" * 300, "url": PRS[0]["url"], "is_draft": True,
                         "author": "bob", "updated_at": "2026-12-01T00:00:00Z"}]
    assert a["issues"] == [{"number": 3, "title": "bug", "url": ISSUES[0]["url"],
                            "updated_at": "2026-12-02T00:00:00Z"}]
    assert a["ci"] == {"workflow": "CI", "status": "completed", "conclusion": "success", "branch": "main",
                       "url": RUNS[0]["url"], "created_at": "2026-12-03T00:00:00Z"}
    assert "SECRET" not in r.text and "gitlab" not in r.text


def test_github_commands(client, repos, fake):
    client.get("/api/github")
    calls = tool_calls(fake, "gh")
    assert len(calls) == 6  # 3 per github repo
    for c in calls:
        a = c["args"]
        assert a[a.index("-R") + 1] in ("o/alpha", "o/beta")
        assert c["env"]["GH_PROMPT_DISABLED"] == "1" and c["env"]["NO_COLOR"] == "1"
        assert isinstance(a, list) and all(isinstance(x, str) for x in a)
    pr = next(c["args"] for c in calls if c["args"][1] == "pr")
    assert pr[:2] == ["gh", "pr"] and "--state" in pr and pr[pr.index("--limit") + 1] == "21"
    assert pr[pr.index("--json") + 1] == "number,title,url,isDraft,author,updatedAt"
    issue = next(c["args"] for c in calls if c["args"][1] == "issue")
    assert issue[:2] == ["gh", "issue"] and "--state" in issue and issue[issue.index("--limit") + 1] == "21"
    assert issue[issue.index("--json") + 1] == "number,title,url,updatedAt"
    run = next(c["args"] for c in calls if c["args"][1] == "run")
    assert run[run.index("--limit") + 1] == "1"


@pytest.mark.parametrize("count,more", [(20, False), (21, True)])
def test_github_prs_limit_and_more(client, repos, fake, count, more):
    prs = [{**PRS[0], "number": n, "title": f"PR {n}"} for n in range(1, count + 1)]
    fake.gh = staticmethod(lambda a: cp(json.dumps(prs)) if a[1] == "pr" else cp("[]"))
    a = client.get("/api/github").json()[key(repos, "alpha")]
    assert len(a["prs"]) == 20 and a["prs_more"] is more
    assert [p["number"] for p in a["prs"]] == list(range(1, 21))
    assert a["issues"] == [] and a["issues_more"] is False
    assert len(tool_calls(fake, "gh")) == 6


@pytest.mark.parametrize("count,more", [(20, False), (21, True)])
def test_github_issues_limit_and_more(client, repos, fake, count, more):
    issues = [{**ISSUES[0], "number": n, "title": f"issue {n}"} for n in range(1, count + 1)]
    fake.gh = staticmethod(lambda a: cp(json.dumps(issues)) if a[1] == "issue" else cp("[]"))
    a = client.get("/api/github").json()[key(repos, "alpha")]
    assert len(a["issues"]) == 20 and a["issues_more"] is more
    assert [i["number"] for i in a["issues"]] == list(range(1, 21))
    assert a["prs"] == [] and a["prs_more"] is False
    assert len(tool_calls(fake, "gh")) == 6


def test_github_empty_lists_and_no_runs(client, repos, fake):
    fake.gh = staticmethod(lambda args: cp("[]"))
    d = client.get("/api/github").json()
    for v in d.values():
        assert v["prs"] == [] and v["prs_more"] is False and v["issues"] == [] and v["issues_more"] is False
        assert v["ci"] is None and v["error"] is None


def test_github_null_conclusion_and_missing_author(client, repos, fake):
    def gh(args):
        if args[1] == "pr":
            return cp(json.dumps([{**PRS[0], "author": None}]))
        if args[1] == "run":
            return cp(json.dumps([{**RUNS[0], "status": "in_progress", "conclusion": ""}]))
        return cp("[]")
    fake.gh = staticmethod(gh)
    a = client.get("/api/github").json()[key(repos, "alpha")]
    assert a["prs"][0]["author"] == ""
    assert a["ci"]["status"] == "in_progress" and a["ci"]["conclusion"] is None


def test_github_per_repo_error_isolated(client, repos, fake):
    ok = fake.gh

    def gh(args):
        if args[args.index("-R") + 1] == "o/beta":
            return cp("", "GraphQL: Could not resolve to a Repository", 1)
        return ok(args)
    fake.gh = staticmethod(gh)
    r = client.get("/api/github")
    assert r.status_code == 200
    d = r.json()
    assert "Could not resolve" in d[key(repos, "beta")]["error"]
    assert d[key(repos, "alpha")]["error"] is None and len(d[key(repos, "alpha")]["prs"]) == 1


def test_github_bad_json_isolated(client, repos, fake):
    ok = fake.gh
    fake.gh = staticmethod(lambda a: cp("not json") if "o/beta" in a else ok(a))
    d = client.get("/api/github").json()
    assert d[key(repos, "beta")]["error"]
    assert d[key(repos, "alpha")]["error"] is None


def test_github_missing_503(client, repos, fake):
    fake.missing = {"gh"}
    r = client.get("/api/github")
    assert r.status_code == 503 and "gh" in r.json()["detail"]
    assert not tool_calls(fake, "gh")


def test_github_not_authenticated_503(client, repos, fake):
    fake.auth = staticmethod(lambda a: cp("", "You are not logged into any GitHub hosts. Token: gho_LEAK", 1))
    r = client.get("/api/github")
    assert r.status_code == 503 and "not authenticated" in r.json()["detail"]
    assert "gho_LEAK" not in r.text
    assert len(auth_calls(fake)) == 1 and not tool_calls(fake, "gh")  # checked once, before any repo
    assert auth_calls(fake)[0]["env"]["GH_PROMPT_DISABLED"] == "1"


def test_github_auth_checked_once_per_recompute(client, repos, fake):
    client.get("/api/github")
    client.get("/api/github")
    assert len(auth_calls(fake)) == 1


@pytest.mark.parametrize("msg", ["could not find o/login", "HTTP 401: Bad credentials (auth)"])
def test_github_per_repo_auth_words_stay_per_repo(client, repos, fake, monkeypatch, msg):
    monkeypatch.setitem(REMOTES, "beta", "git@github.com:o/login.git")
    ok = fake.gh
    fake.gh = staticmethod(lambda a: cp("", msg, 1) if "o/login" in a else ok(a))
    r = client.get("/api/github")
    assert r.status_code == 200
    assert msg in r.json()[key(repos, "beta")]["error"]
    assert r.json()[key(repos, "alpha")]["error"] is None


def test_github_partial_data_kept(client, repos, fake):
    ok = fake.gh

    def gh(args):
        if args[1] == "issue":
            return cp("", "issues are disabled", 1)
        if args[1] == "run":
            return cp("not json")
        return ok(args)
    fake.gh = staticmethod(gh)
    a = client.get("/api/github").json()[key(repos, "alpha")]
    assert len(a["prs"]) == 1 and a["issues"] == [] and a["ci"] is None
    assert a["error"].startswith("issues: issues are disabled; ci: ")
    assert "prs" not in a["error"]


def test_github_vercel_reuse_last_repo_list(client, repos, fake):
    client.get("/api/repos")
    n = len(tool_calls(fake, "git"))
    client.get("/api/github")
    client.get("/api/vercel")
    client.get("/api/github?refresh=1")
    assert len(tool_calls(fake, "git")) == n  # no rescan: the /api/repos result is reused


def test_github_vercel_scan_when_no_repo_list_yet(client, repos, fake):
    client.get("/api/vercel")
    n = len(tool_calls(fake, "git"))
    assert n > 0
    client.get("/api/github")
    assert len(tool_calls(fake, "git")) == n


@pytest.mark.parametrize("mod, fn", [(github, "github_info"), (vercel_ctl, "vercel_info")])
def test_concurrent_cache_miss_computes_once(repos, fake, monkeypatch, mod, fn):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    real = gitrepos.last_repos
    counts = []

    def slow():  # hold the recompute long enough for the other requests to queue on the lock
        counts.append(1)
        threading.Event().wait(0.3)
        return real()
    monkeypatch.setattr(gitrepos, "last_repos", slow)
    with ThreadPoolExecutor(4) as pool:
        results = [f.result() for f in [pool.submit(getattr(mod, fn)) for _ in range(4)]]
    assert len(counts) == 1 and all(r is results[0] for r in results)


def test_github_cached_and_refresh(client, repos, fake):
    first = client.get("/api/github").json()
    n = len(fake.calls)
    assert client.get("/api/github").json() == first
    assert client.get("/api/github?refresh=0").json() == first
    assert len(fake.calls) == n  # no subprocess at all (git included)
    client.get("/api/github?refresh=1")
    assert len(tool_calls(fake, "gh")) == 12


def test_github_cache_expires(client, repos, fake, monkeypatch):
    client.get("/api/github")
    github._cache["t"] -= github.TTL + 1
    client.get("/api/github")
    assert len(tool_calls(fake, "gh")) == 12


@pytest.mark.parametrize("q", ["refresh=2", "refresh=-1", "refresh=x"])
def test_github_bad_refresh_422(client, repos, fake, q):
    assert client.get(f"/api/github?{q}").status_code == 422


def test_github_vercel_require_token(anon, repos, fake):
    assert anon.get("/api/github").status_code == 403
    assert anon.get("/api/vercel").status_code == 403
    assert not fake.calls


# ---- A6: vercel ----

def test_vercel_shape_junk_and_iso(client, repos, fake):
    r = client.get("/api/vercel")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {key(repos, "beta"), key(repos, "gamma")}  # alpha has no .vercel/project.json
    b = d[key(repos, "beta")]
    assert set(b) == {"project", "deployments", "error"}
    assert b["project"] == "beta-web" and b["error"] is None
    assert b["deployments"] == [
        {"url": "https://beta-abc.vercel.app", "state": "READY", "target": "production",
         "created_at": "1970-01-02T00:00:00+00:00"},
        {"url": "https://beta-def.vercel.app", "state": "ERROR", "target": None,
         "created_at": "1970-01-01T00:00:01.500000+00:00"}]
    assert d[key(repos, "gamma")]["project"] == "beta-dep"  # fallback to deployments[0].name


def test_vercel_command(client, repos, fake):
    client.get("/api/vercel")
    calls = tool_calls(fake, "vercel")
    assert sorted(os.path.basename(c["cwd"]) for c in calls) == ["beta", "gamma"]
    for c in calls:
        assert c["args"] == ["vercel", "list", "--json", "-n", "3"]
        assert c["timeout"] == 45
        assert c["env"]["CI"] == "1" and c["env"]["NO_COLOR"] == "1"
        # cmd.exe must not resolve vercel.cmd's bare `node` from the repo cwd (B1)
        assert c["env"]["NoDefaultCurrentDirectoryInExePath"] == "1"
        assert c["env"]["PATH"] == os.environ["PATH"]  # merged into os.environ, not replacing it


def test_vercel_parse_list_junk():
    assert vercel_ctl.parse_list('warn: x\n> y\n{"deployments": []}\ntrailing') == {"deployments": []}
    with pytest.raises(ValueError):
        vercel_ctl.parse_list("no json here")


def test_vercel_per_repo_error_isolated(client, repos, fake):
    def v(args, cwd):
        if os.path.basename(cwd) == "gamma":
            return cp("", "Error: Project not found", 1)
        return cp(VERCEL_OUT)
    fake.vercel = staticmethod(v)
    d = client.get("/api/vercel").json()
    assert "Project not found" in d[key(repos, "gamma")]["error"]
    assert d[key(repos, "gamma")]["deployments"] == []
    assert d[key(repos, "beta")]["error"] is None and len(d[key(repos, "beta")]["deployments"]) == 2


@pytest.mark.parametrize("out", ["no json", '{"deployments": [{"url": "x"}]}', '{"deployments": [{"createdAt": 1}]}'])
def test_vercel_bad_output_isolated(client, repos, fake, out):
    fake.vercel = staticmethod(lambda a, cwd: cp(out) if os.path.basename(cwd) == "gamma" else cp(VERCEL_OUT))
    r = client.get("/api/vercel")
    assert r.status_code == 200
    d = r.json()
    assert d[key(repos, "gamma")]["error"]
    assert d[key(repos, "beta")]["error"] is None


def test_vercel_timeout_isolated(client, repos, fake):
    from fastapi import HTTPException

    def v(args, cwd):
        if os.path.basename(cwd) == "gamma":
            raise HTTPException(504, "vercel timed out after 45s")
        return cp(VERCEL_OUT)
    fake.vercel = staticmethod(v)
    d = client.get("/api/vercel").json()
    assert "timed out" in d[key(repos, "gamma")]["error"]
    assert d[key(repos, "beta")]["error"] is None


def test_vercel_missing_503(client, repos, fake):
    fake.missing = {"vercel"}
    r = client.get("/api/vercel")
    assert r.status_code == 503 and "vercel" in r.json()["detail"]
    assert not tool_calls(fake, "vercel")


def test_vercel_cached_and_refresh(client, repos, fake):
    first = client.get("/api/vercel").json()
    n = len(fake.calls)
    assert client.get("/api/vercel").json() == first
    assert len(fake.calls) == n
    client.get("/api/vercel?refresh=1")
    assert len(tool_calls(fake, "vercel")) == 4


def test_github_and_vercel_caches_independent(client, repos, fake):
    client.get("/api/github")
    client.get("/api/vercel")
    assert len(tool_calls(fake, "vercel")) == 2
