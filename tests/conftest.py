import subprocess

import pytest
from fastapi.testclient import TestClient

from app import config, gitrepos, util
from app.main import TOKEN, app

BASE = "http://127.0.0.1:8765"


@pytest.fixture
def client():
    """Client that sends the token on every request (required on all /api/*)."""
    return TestClient(app, base_url=BASE, headers={"X-DCC-Token": TOKEN})


@pytest.fixture
def anon():
    """Client without token."""
    return TestClient(app, base_url=BASE)


@pytest.fixture
def auth():
    return {"X-DCC-Token": TOKEN}


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    """Never touch real repos, git, docker, VS Code or Explorer."""
    monkeypatch.setitem(config.CFG, "scan_roots", [str(tmp_path / "roots")])
    gitrepos._cache.clear()
    monkeypatch.setattr(gitrepos, "_last", [])

    def no_real_run(*a, **k):
        raise AssertionError(f"unmocked subprocess call: {a}")

    monkeypatch.setattr(util.subprocess, "run", no_real_run)
    monkeypatch.setattr(subprocess, "Popen", no_real_run)
    monkeypatch.setattr("os.startfile", no_real_run, raising=False)
    yield
    gitrepos._cache.clear()


@pytest.fixture
def fake_run(monkeypatch):
    """Replace util.run; returns a list of recorded calls. Set .result to control output."""
    calls = []

    class Fake:
        result = subprocess.CompletedProcess([], 0, "", "")
        handler = None

    def run(args, cwd=None, timeout=30, env=None):
        calls.append({"args": args, "cwd": cwd, "timeout": timeout, "env": env})
        if Fake.handler:
            return Fake.handler(args)
        return Fake.result

    monkeypatch.setattr(util, "run", run)
    monkeypatch.setattr(util.shutil, "which", lambda name: f"C:/fake/{name}.exe")
    Fake.calls = calls
    return Fake


def cp(stdout="", stderr="", code=0):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def git_path(args):
    """Repo path from a git argv, independent of extra -c / --no-optional-locks flags."""
    return args[args.index("-C") + 1]
