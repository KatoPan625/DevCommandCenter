"""Criteria 6, 7, 8 + scan and project type detection."""
import os

import pytest

from app import config, gitrepos, projects
from app.main import app as _app  # noqa: F401
from tests.conftest import cp, git_path

# ---- 7: porcelain v2 parser ----

def test_parse_with_ab():
    out = ("# branch.oid abc123\n# branch.head main\n# branch.upstream origin/main\n"
           "# branch.ab +3 -2\n")
    assert gitrepos.parse_status(out) == {"branch": "main", "ahead": 3, "behind": 2,
                                          "changed": 0, "dirty": False}


def test_parse_ab_zero():
    s = gitrepos.parse_status("# branch.oid a\n# branch.head main\n# branch.upstream o/m\n# branch.ab +0 -0\n")
    assert (s["ahead"], s["behind"]) == (0, 0)


def test_parse_no_upstream():
    s = gitrepos.parse_status("# branch.oid abc\n# branch.head feature\n")
    assert s["branch"] == "feature"
    assert s["ahead"] is None and s["behind"] is None


def test_parse_upstream_gone_no_ab():
    s = gitrepos.parse_status("# branch.oid abc\n# branch.head f\n# branch.upstream origin/f\n")
    assert s["ahead"] is None and s["behind"] is None


def test_parse_detached():
    s = gitrepos.parse_status("# branch.oid abc\n# branch.head (detached)\n")
    assert s["branch"] == "(detached)"
    assert s["ahead"] is None


def test_parse_initial():
    s = gitrepos.parse_status("# branch.oid (initial)\n# branch.head master\n? new.txt\n")
    assert s["branch"] == "master"
    assert s["changed"] == 1 and s["dirty"] is True


def test_parse_entries_1_2_u_q():
    out = ("# branch.oid abc\n# branch.head main\n"
           "1 .M N... 100644 100644 100644 aaa bbb file a.txt\n"
           "2 R. N... 100644 100644 100644 aaa bbb R100 new.txt\told.txt\n"
           "u UU N... 100644 100644 100644 100644 a b c conflict.txt\n"
           "? untracked file.txt\n")
    s = gitrepos.parse_status(out)
    assert s["changed"] == 4 and s["dirty"] is True


def test_parse_crlf_and_empty():
    assert gitrepos.parse_status("")["changed"] == 0
    s = gitrepos.parse_status("# branch.head main\r\n? x\r\n\r\n")
    assert s["branch"] == "main" and s["changed"] == 1


def test_parse_branch_with_spaces_kept():
    assert gitrepos.parse_status("# branch.head feat/a-b\n")["branch"] == "feat/a-b"


# ---- project type detection ----

@pytest.mark.parametrize("files,expected", [
    (["package.json"], "node"),
    (["pyproject.toml"], "python"),
    (["requirements.txt"], "python"),
    (["setup.py"], "python"),
    (["Cargo.toml"], "rust"),
    (["go.mod"], "go"),
    (["pom.xml"], "java"),
    (["build.gradle"], "java"),
    (["build.gradle.kts"], "java"),
    (["App.sln"], "dotnet"),
    (["App.csproj"], "dotnet"),
    (["README.md"], "unknown"),
    ([], "unknown"),
    (["package.json", "requirements.txt"], "node"),
])
def test_project_type(tmp_path, files, expected):
    for f in files:
        (tmp_path / f).write_text("")
    assert projects.detect(str(tmp_path))["project_type"] == expected


@pytest.mark.parametrize("d", [".venv", "venv"])
def test_has_venv(tmp_path, d):
    (tmp_path / d).mkdir()
    r = projects.detect(str(tmp_path))
    assert r["has_venv"] is True and r["has_node_modules"] is False


def test_has_node_modules_and_venv_file_not_dir(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "venv").write_text("not a dir")
    r = projects.detect(str(tmp_path))
    assert r["has_node_modules"] is True and r["has_venv"] is False


def test_detect_missing_dir(tmp_path):
    assert projects.detect(str(tmp_path / "nope")) == {
        "project_type": "unknown", "has_venv": False, "has_node_modules": False}


# ---- scan ----

@pytest.fixture
def roots(tmp_path):
    r = tmp_path / "roots"
    (r / "alpha" / ".git").mkdir(parents=True)
    (r / "alpha" / "package.json").write_text("{}")
    (r / "alpha" / "inner" / ".git").mkdir(parents=True)          # inside a repo: not descended
    (r / "group" / "beta" / ".git").mkdir(parents=True)           # depth 2
    (r / "group" / "beta" / ".venv").mkdir()
    (r / "group" / "deep" / "gamma" / ".git").mkdir(parents=True)  # depth 3: beyond default
    (r / "node_modules" / "pkg" / ".git").mkdir(parents=True)     # skipped
    (r / ".venv" / "x" / ".git").mkdir(parents=True)              # skipped
    (r / "wt").mkdir()
    (r / "wt" / ".git").write_text("gitdir: elsewhere")            # .git file = repo
    (r / "plain").mkdir()
    return r


def test_scan(roots, monkeypatch):
    monkeypatch.setitem(config.CFG, "scan_depth", 2)
    found = sorted(os.path.relpath(p, roots) for p in gitrepos.scan())
    assert found == sorted(["alpha", os.path.join("group", "beta"), "wt"])
    assert gitrepos.is_allowed(str(roots / "alpha"))
    assert not gitrepos.is_allowed(str(roots / "plain"))
    assert not gitrepos.is_allowed(str(roots / "alpha" / "inner"))


def test_scan_depth_3(roots, monkeypatch):
    monkeypatch.setitem(config.CFG, "scan_depth", 3)
    names = {os.path.basename(p) for p in gitrepos.scan()}
    assert "gamma" in names


def test_scan_missing_root_ok(tmp_path, monkeypatch):
    monkeypatch.setitem(config.CFG, "scan_roots", [str(tmp_path / "missing")])
    assert gitrepos.scan() == []


def test_is_allowed_rescans_when_cache_empty(roots):
    gitrepos._cache.clear()
    assert gitrepos.is_allowed(str(roots / "wt"))


# ---- 6: /api/repos ----

STATUS_NO_UPSTREAM = "# branch.oid abc\n# branch.head main\n1 .M N... 1 1 1 a b f.txt\n? n.txt\n"
STATUS_AB = "# branch.oid abc\n# branch.head dev\n# branch.upstream origin/dev\n# branch.ab +1 -4\n"
CONTRACT = {"name", "path", "branch", "dirty", "changed", "ahead", "behind", "last_commit",
            "project_type", "has_venv", "has_node_modules", "error", "key", "github", "vercel_linked"}


def _git_handler(status_by_name):
    def h(args):
        path = git_path(args)
        name = os.path.basename(path)
        if "status" in args:
            v = status_by_name[name]
            return v if not isinstance(v, str) else cp(v)
        if "log" in args:
            return cp("abc1234\x1fFix thing\x1f2026-12-01T10:00:00+07:00\n")
        return cp()
    return h


def test_api_repos(client, roots, fake_run):
    fake_run.handler = _git_handler({
        "alpha": STATUS_NO_UPSTREAM,
        "beta": STATUS_AB,
        "wt": cp("", "fatal: detected dubious ownership in repository", 128),
    })
    r = client.get("/api/repos")
    assert r.status_code == 200
    repos = {x["name"]: x for x in r.json()}
    assert set(repos) == {"alpha", "beta", "wt"}
    for x in repos.values():
        assert set(x) == CONTRACT

    a = repos["alpha"]
    assert a["branch"] == "main" and a["dirty"] is True and a["changed"] == 2
    assert a["ahead"] is None and a["behind"] is None
    assert a["project_type"] == "node" and a["error"] is None
    assert a["last_commit"] == {"hash": "abc1234", "subject": "Fix thing", "date": "2026-12-01T10:00:00+07:00"}

    b = repos["beta"]
    assert (b["ahead"], b["behind"], b["dirty"]) == (1, 4, False)
    assert b["has_venv"] is True

    w = repos["wt"]
    assert "dubious ownership" in w["error"]
    assert w["branch"] is None and w["last_commit"] is None

    # never modifies git config: the only `git config` call is the read-only filter listing
    cfg = [c["args"] for c in fake_run.calls if "config" in c["args"]]
    assert cfg and all(a[a.index("config"):] == ["config", "-z", "--name-only", "--get-regexp", r"^filter\."]
                       for a in cfg)
    assert [x["name"] for x in r.json()] == sorted(repos, key=str.lower)


def test_api_repos_initial_repo_last_commit_none(client, roots, fake_run):
    def h(args):
        if "status" in args:
            return cp("# branch.oid (initial)\n# branch.head master\n")
        if "log" in args:
            return cp("", "fatal: your current branch 'master' does not have any commits yet", 128)
        return cp()
    fake_run.handler = h
    r = client.get("/api/repos")
    assert r.status_code == 200
    for x in r.json():
        assert x["last_commit"] is None and x["branch"] == "master" and x["error"] is None


def test_api_repos_one_repo_timeout_not_whole_list(client, roots, fake_run):
    from fastapi import HTTPException

    def h(args):
        if os.path.basename(git_path(args)) == "beta":
            raise HTTPException(504, "git timed out after 15s")
        return cp(STATUS_NO_UPSTREAM) if "status" in args else cp()
    fake_run.handler = h
    r = client.get("/api/repos")
    assert r.status_code == 200
    repos = {x["name"]: x for x in r.json()}
    assert "timed out" in repos["beta"]["error"]
    assert repos["alpha"]["error"] is None


def test_fetch_uses_env_and_timeout(client, roots, fake_run, auth, monkeypatch):
    monkeypatch.setitem(config.CFG, "fetch_timeout", 77)
    fake_run.handler = _git_handler({"alpha": STATUS_AB, "beta": STATUS_AB, "wt": STATUS_AB})
    r = client.post("/api/repos/fetch", headers=auth)
    assert r.status_code == 200 and len(r.json()) == 3
    fetches = [c for c in fake_run.calls if "fetch" in c["args"]]
    assert len(fetches) == 3
    for c in fetches:
        assert c["args"][-2:] == ["--all", "--prune"]
        assert c["timeout"] == 77
        assert c["env"]["GIT_TERMINAL_PROMPT"] == "0" and c["env"]["GCM_INTERACTIVE"] == "never"


def test_status_disables_repo_filter_drivers(client, roots, fake_run):
    def h(args):
        if "config" in args:
            return cp("filter.lfs.clean\0filter.lfs.smudge\0filter.a.B.process\0")
        return cp(STATUS_AB) if "status" in args else cp()
    fake_run.handler = h
    assert client.get("/api/repos").status_code == 200
    status = [c["args"] for c in fake_run.calls if "status" in c["args"]]
    assert len(status) == 3
    for a in status:
        flags = a[:a.index("-C")]
        for n in ("lfs", "a.B"):
            for k in ("clean=", "smudge=", "process=", "required=false"):
                assert flags[flags.index(f"filter.{n}.{k}") - 1] == "-c"
        assert "--ignore-submodules=dirty" in a
    # without filters in config only the base hardening is added
    fake_run.calls.clear()
    fake_run.handler = _git_handler({"alpha": STATUS_AB, "beta": STATUS_AB, "wt": STATUS_AB})
    client.get("/api/repos")
    a = next(c["args"] for c in fake_run.calls if "status" in c["args"])
    assert a[:a.index("-C")] == ["git", *gitrepos.SAFE]


def test_remote_read_even_when_status_fails(client, roots, fake_run):
    def h(args):
        if "status" in args:
            return cp("", "fatal: detected dubious ownership in repository", 128)
        if "remote" in args:
            return cp("git@github.com:o/r.git\n")
        return cp()
    fake_run.handler = h
    for x in client.get("/api/repos").json():
        assert x["github"] == "o/r" and "dubious ownership" in x["error"]


def test_git_errors_redact_url_credentials(client, roots, fake_run, auth):
    def h(args):
        if "fetch" in args:
            return cp("", "fatal: unable to access 'https://alice:ghp_TOKEN@github.com/o/r.git/': 403", 128)
        if "status" in args:
            return cp("", "warning: ssh://bob@host.example/x failed", 128)
        return cp()
    fake_run.handler = h
    r = client.post("/api/repos/fetch", headers=auth)
    assert r.status_code == 200
    assert "ghp_TOKEN" not in r.text and "alice" not in r.text and "bob" not in r.text
    assert "https://***@github.com/o/r.git" in r.json()[0]["error"]


# ---- 8: /api/open ----

def test_open_path_not_in_repos_403(client, roots, auth):
    r = client.post("/api/open", headers=auth, json={"path": str(roots / "plain"), "app": "explorer"})
    assert r.status_code == 403
    assert "detail" in r.json()


def test_open_bad_app_422(client, roots, auth):
    r = client.post("/api/open", headers=auth, json={"path": str(roots / "alpha"), "app": "notepad"})
    assert r.status_code == 422


def test_open_missing_field_422(client, auth):
    assert client.post("/api/open", headers=auth, json={"app": "vscode"}).status_code == 422


@pytest.mark.parametrize("ch", list('"%&|<>^!'))
def test_open_vscode_bad_chars_400(client, roots, auth, ch, tmp_path):
    p = roots / f"a{ch}b" if ch not in '"<>|' else roots / "alpha"
    path = str(p) if ch not in '"<>|' else str(p) + ch
    r = client.post("/api/open", headers=auth, json={"path": path, "app": "vscode"})
    assert r.status_code == 400


def test_open_vscode_amp_in_real_repo_400(client, tmp_path, auth):
    repo = tmp_path / "roots" / "a&b"
    (repo / ".git").mkdir(parents=True)
    r = client.post("/api/open", headers=auth, json={"path": str(repo), "app": "vscode"})
    assert r.status_code == 400


def test_open_explorer_ok(client, roots, auth, monkeypatch):
    opened = []
    monkeypatch.setattr("os.startfile", opened.append, raising=False)
    r = client.post("/api/open", headers=auth, json={"path": str(roots / "alpha"), "app": "explorer"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert opened == [str(roots / "alpha")]


def test_open_vscode_ok(client, roots, auth, monkeypatch):
    import subprocess

    from app import util
    launched = []
    monkeypatch.setattr(util.shutil, "which", lambda n: "C:/fake/code.cmd" if n == "code" else None)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: launched.append((args, kw)))
    r = client.post("/api/open", headers=auth, json={"path": str(roots / "alpha"), "app": "vscode"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    args, kw = launched[0]
    assert args == ["C:/fake/code.cmd", str(roots / "alpha")]
    assert kw.get("shell") in (None, False)


def test_open_vscode_missing_503(client, roots, auth, monkeypatch):
    from app import util
    monkeypatch.setattr(util.shutil, "which", lambda n: None)
    r = client.post("/api/open", headers=auth, json={"path": str(roots / "alpha"), "app": "vscode"})
    assert r.status_code == 503 and "detail" in r.json()
