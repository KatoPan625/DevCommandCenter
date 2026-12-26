"""Criteria 9, 10, 11, 12, 14."""
import json
import subprocess

import pytest
from fastapi import HTTPException

from app import config, docker_ctl, util
from tests.conftest import cp

PS_OUT = "\n".join([
    json.dumps({"ID": "a" * 64, "Names": "web", "Image": "nginx", "Status": "Up 2 hours",
                "State": "running", "Ports": "0.0.0.0:80->80/tcp", "Extra": "x"}),
    "",
    "not json",
    json.dumps({"ID": "b1", "Names": "db", "Image": "postgres", "Status": "Exited (0)", "State": "exited",
                "Ports": ""}),
])


def test_docker_list(client, fake_run):
    fake_run.result = cp(PS_OUT)
    r = client.get("/api/docker")
    assert r.status_code == 200
    assert r.json() == [
        {"id": "a" * 64, "name": "web", "image": "nginx", "status": "Up 2 hours", "state": "running",
         "ports": "0.0.0.0:80->80/tcp"},
        {"id": "b1", "name": "db", "image": "postgres", "status": "Exited (0)", "state": "exited", "ports": ""},
    ]
    assert fake_run.calls[0]["args"] == ["docker", "ps", "-a", "--no-trunc", "--format", "{{json .}}"]


def test_docker_daemon_down_503(client, fake_run):
    fake_run.result = cp("", "error during connect: daemon not running", 1)
    r = client.get("/api/docker")
    assert r.status_code == 503
    assert "daemon not running" in r.json()["detail"]


def test_docker_action_ok(client, fake_run, auth, monkeypatch):
    monkeypatch.setitem(config.CFG, "docker_timeout", 12)
    r = client.post("/api/docker/web_1.x-y/restart", headers=auth)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert fake_run.calls[0]["args"] == ["docker", "restart", "web_1.x-y"]
    assert fake_run.calls[0]["timeout"] == 12


# 9
@pytest.mark.parametrize("cid", ["-rm", "a;b", "_x", ".x"])
def test_docker_bad_id_400_via_http(client, fake_run, auth, cid):
    r = client.post(f"/api/docker/{cid}/start", headers=auth)
    assert r.status_code == 400 and "detail" in r.json()
    assert client.get(f"/api/docker/{cid}/logs").status_code == 400
    assert fake_run.calls == []


@pytest.mark.parametrize("cid", ["../x", "a/b", "a b", "", "a\nb", "a;b", "-rm"])
def test_docker_bad_id_direct(fake_run, cid):
    with pytest.raises(HTTPException) as e:
        docker_ctl.action(cid, "start")
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        docker_ctl.logs(cid, 10)
    assert e.value.status_code == 400
    assert fake_run.calls == []


def test_docker_slash_id_encoded_url_never_runs(client, fake_run, auth):
    r = client.post("/api/docker/..%2Fx/start", headers=auth)
    assert r.status_code in (400, 404)
    assert fake_run.calls == []


@pytest.mark.parametrize("act", ["kill", "rm", "START", "exec"])
def test_docker_bad_action(client, fake_run, auth, act):
    r = client.post(f"/api/docker/abc/{act}", headers=auth)
    assert r.status_code in (400, 404)
    assert fake_run.calls == []


@pytest.mark.parametrize("tail", [0, 99999, -1, "abc"])
def test_logs_tail_422(client, fake_run, tail):
    assert client.get(f"/api/docker/abc/logs?tail={tail}").status_code == 422
    assert fake_run.calls == []


def test_logs_ok(client, fake_run):
    fake_run.result = cp("out\n", "err\n")
    r = client.get("/api/docker/abc/logs?tail=2000")
    assert r.status_code == 200 and r.json() == {"lines": "out\nerr\n"}
    assert fake_run.calls[0]["args"] == ["docker", "logs", "--tail", "2000", "abc"]


def test_logs_truncated_to_64kb(client, fake_run):
    fake_run.result = cp("x" * 70000 + "END", "")
    lines = client.get("/api/docker/abc/logs").json()["lines"]
    assert len(lines) <= 64 * 1024 and lines.endswith("END")


def test_logs_default_tail_200(client, fake_run):
    client.get("/api/docker/abc/logs")
    assert fake_run.calls[0]["args"] == ["docker", "logs", "--tail", "200", "abc"]


# 10: which -> None through the real util.run
@pytest.fixture
def no_tools(monkeypatch):
    monkeypatch.setattr(util.shutil, "which", lambda name: None)


def test_docker_missing_503(client, no_tools):
    r = client.get("/api/docker")
    assert r.status_code == 503
    assert "docker" in r.json()["detail"]


def test_docker_logs_missing_503(client, no_tools):
    assert client.get("/api/docker/abc/logs").status_code == 503


def test_git_missing_503(client, no_tools):
    r = client.get("/api/repos")
    assert r.status_code == 503
    assert "git" in r.json()["detail"]


def test_git_missing_fetch_503(client, no_tools, auth):
    assert client.post("/api/repos/fetch", headers=auth).status_code == 503


def test_script_tool_missing_503(client, no_tools, auth):
    r = client.post("/api/scripts/git-version/run", headers=auth)
    assert r.status_code == 503 and "detail" in r.json()


def test_filenotfound_503(monkeypatch):
    monkeypatch.setattr(util.shutil, "which", lambda n: "C:/fake/x.exe")

    def boom(*a, **k):
        raise FileNotFoundError("gone")
    monkeypatch.setattr(util.subprocess, "run", boom)
    with pytest.raises(HTTPException) as e:
        util.run(["x"])
    assert e.value.status_code == 503


# 11: TimeoutExpired through the real util.run
@pytest.fixture
def timeout_run(monkeypatch):
    seen = {}
    monkeypatch.setattr(util.shutil, "which", lambda name: f"C:/fake/{name}.exe")

    def run(args, **kw):
        seen.update(kw, args=args)
        raise subprocess.TimeoutExpired(args, kw.get("timeout"))
    monkeypatch.setattr(util.subprocess, "run", run)
    return seen


def test_docker_timeout_504(client, timeout_run):
    r = client.get("/api/docker")
    assert r.status_code == 504 and "timed out" in r.json()["detail"]


def test_script_timeout_504(client, timeout_run, auth):
    assert client.post("/api/scripts/git-version/run", headers=auth).status_code == 504


def test_util_run_kwargs(timeout_run):
    with pytest.raises(HTTPException):
        util.run(["git", "--version"], timeout=5)
    assert timeout_run["args"] == ["C:/fake/git.exe", "--version"]
    assert timeout_run["shell"] is False
    assert timeout_run["encoding"] == "utf-8" and timeout_run["errors"] == "replace"
    assert timeout_run["capture_output"] is True and timeout_run["timeout"] == 5
    assert timeout_run["creationflags"] == util.NO_WINDOW


# 12
def test_scripts_list_hides_cmd(client):
    r = client.get("/api/scripts")
    assert r.status_code == 200
    for s in r.json():
        assert set(s) == {"id", "name", "cwd"}


def test_unknown_script_404(client, auth, fake_run):
    r = client.post("/api/scripts/nope/run", headers=auth)
    assert r.status_code == 404 and r.json() == {"detail": "unknown script id"}
    assert fake_run.calls == []


def test_run_script_ok(client, auth, fake_run):
    fake_run.result = cp("git version 2.55.0\n", "", 0)
    r = client.post("/api/scripts/git-version/run", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"exit_code", "stdout", "stderr", "duration"}
    assert d["exit_code"] == 0 and d["stdout"] == "git version 2.55.0\n" and d["stderr"] == ""
    assert isinstance(d["duration"], float) and d["duration"] >= 0
    assert fake_run.calls[0]["args"] == ["git", "--version"]
    assert fake_run.calls[0]["cwd"] == config.ROOT / "."


def test_run_script_nonzero_and_truncate(client, auth, fake_run):
    big = "x" * 70000 + "END"
    fake_run.result = cp(big, big, 3)
    d = client.post("/api/scripts/git-version/run", headers=auth).json()
    assert d["exit_code"] == 3
    assert len(d["stdout"]) == 64 * 1024 and d["stdout"].endswith("END")
    assert len(d["stderr"]) == 64 * 1024


# 14
EXAMPLE = {"port": 9999, "scan_roots": ["C:\\x"], "scripts": [
    {"id": "a", "name": "A", "cmd": ["git", "--version"]}]}


def test_load_falls_back_to_example(tmp_path):
    (tmp_path / "config.example.json").write_text(json.dumps(EXAMPLE), encoding="utf-8")
    cfg = config.load(tmp_path)
    assert cfg["port"] == 9999
    assert cfg["scan_depth"] == 2 and cfg["docker_timeout"] == 30  # defaults
    assert cfg["scripts"][0]["cwd"] == "." and cfg["scripts"][0]["timeout"] == 60


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_config_json_wins(tmp_path, encoding):
    (tmp_path / "config.example.json").write_text(json.dumps(EXAMPLE), encoding="utf-8")
    (tmp_path / "config.json").write_text(json.dumps({"port": 1234}), encoding=encoding)
    assert config.load(tmp_path)["port"] == 1234


def test_load_rejects_malformed_json(tmp_path):
    (tmp_path / "config.json").write_text('{\n  "port": }', encoding="utf-8")
    with pytest.raises(ValueError, match=r"^config: config\.json: .*line 2 column 11\b"):
        config.load(tmp_path)


def test_load_rejects_non_utf8(tmp_path):
    (tmp_path / "config.json").write_text('{"port": 1234}', encoding="utf-16")  # PowerShell 5.1 ">"
    with pytest.raises(ValueError, match=r"^config: config\.json: "):
        config.load(tmp_path)


def test_real_project_has_no_config_json_and_loads_example():
    assert not (config.ROOT / "config.json").exists()
    cfg = config.load()
    assert cfg["port"] == 8765
    assert {s["id"] for s in cfg["scripts"]} >= {"git-version"}


@pytest.mark.parametrize("bad", [
    {"scripts": [{"id": "a", "name": "A", "cmd": "git --version"}]},  # cmd string
    {"scripts": [{"id": "a", "name": "A", "cmd": []}]},
    {"scripts": [{"id": "a", "name": "A", "cmd": ["x"]}, {"id": "a", "name": "B", "cmd": ["y"]}]},
    {"port": 0},
    {"port": "8765"},
    {"scan_depth": 0},
    {"git_timeout": -1},
    {"scan_roots": "D:\\"},
    [],
])
def test_load_rejects_invalid(tmp_path, bad):
    (tmp_path / "config.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        config.load(tmp_path)
