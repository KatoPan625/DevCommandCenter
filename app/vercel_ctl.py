"""Latest Vercel deployments for repos linked with `.vercel/project.json` (read-only)."""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from app import gitrepos, util

TTL = 180
TIMEOUT = 45
_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()


def parse_list(out: str) -> dict:
    """Parse `vercel list --json` stdout, skipping any non-JSON lines before the first '{'."""
    start = out.find("{")
    if start < 0:
        raise ValueError("no JSON in vercel output")
    data, _ = json.JSONDecoder().raw_decode(out[start:])
    return data


def _iso(ms) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def _info(path: str) -> dict:
    info = {"project": None, "deployments": [], "error": None}
    try:
        info["project"] = json.loads(Path(path, ".vercel", "project.json").read_text(encoding="utf-8")) \
            .get("projectName")
    except (OSError, ValueError, AttributeError):
        pass
    try:
        # vercel.cmd runs bare `node`; without NoDefaultCurrentDirectoryInExePath cmd.exe would
        # pick node.exe/node.cmd from the (untrusted) repo cwd before PATH.
        r = util.run(["vercel", "list", "--json", "-n", "3"], cwd=path, timeout=TIMEOUT,
                     env={**os.environ, "CI": "1", "NO_COLOR": "1", "NoDefaultCurrentDirectoryInExePath": "1"})
        if r.returncode:
            raise RuntimeError(r.stderr.strip()[-1000:] or f"vercel exit {r.returncode}")
        deps = parse_list(r.stdout).get("deployments") or []
        info["deployments"] = [{"url": f"https://{d['url']}", "state": d.get("state") or "",
                                "target": d.get("target"), "created_at": _iso(d["createdAt"])} for d in deps]
        if not info["project"] and deps:
            info["project"] = deps[0].get("name")
    except HTTPException as e:
        if e.status_code == 503:  # vercel missing
            raise
        info["error"] = str(e.detail)
    except (RuntimeError, ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError) as e:
        info["error"] = (str(e) or type(e).__name__)[:1000]
    return info


def _fresh() -> bool:
    return _cache["data"] is not None and time.monotonic() - _cache["t"] < TTL


def vercel_info(refresh: bool = False) -> dict:
    if not refresh and _fresh():
        return _cache["data"]
    with _lock:
        if not refresh and _fresh():  # another request recomputed while we waited
            return _cache["data"]
        util.exe("vercel")  # vercel missing -> 503
        repos = [r for r in gitrepos.last_repos() if r["vercel_linked"]]
        with ThreadPoolExecutor(max_workers=3) as pool:
            infos = list(pool.map(lambda r: _info(r["path"]), repos))
        data = {r["key"]: i for r, i in zip(repos, infos)}
        _cache.update(t=time.monotonic(), data=data)
        return data
