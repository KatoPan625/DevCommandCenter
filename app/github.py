"""Open PRs, issues and latest CI run per repo via the gh CLI (read-only)."""
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

from app import gitrepos, util

SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
LIMIT = 20
TTL = 180
TIMEOUT = 30
_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()


def _env() -> dict:
    return {**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}


def _gh(slug: str, *args: str) -> list:
    r = util.run(["gh", *args, "-R", slug], timeout=TIMEOUT, env=_env())
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"gh exit {r.returncode}")
    return json.loads(r.stdout or "[]")


def _prs(slug: str) -> tuple[list, bool]:
    raw = _gh(slug, "pr", "list", "--state", "open", "--limit", str(LIMIT + 1),
              "--json", "number,title,url,isDraft,author,updatedAt")
    return ([{"number": p["number"], "title": p["title"][:300], "url": p["url"], "is_draft": p["isDraft"],
              "author": (p.get("author") or {}).get("login", ""), "updated_at": p["updatedAt"]}
             for p in raw[:LIMIT]], len(raw) > LIMIT)


def _issues(slug: str) -> tuple[list, bool]:
    raw = _gh(slug, "issue", "list", "--state", "open", "--limit", str(LIMIT + 1),
              "--json", "number,title,url,updatedAt")
    return ([{"number": i["number"], "title": i["title"][:300], "url": i["url"], "updated_at": i["updatedAt"]}
             for i in raw[:LIMIT]], len(raw) > LIMIT)


def _ci(slug: str) -> dict | None:
    runs = _gh(slug, "run", "list", "--limit", "1", "--json", "workflowName,status,conclusion,headBranch,url,createdAt")
    if not runs:
        return None
    c = runs[0]
    return {"workflow": c["workflowName"], "status": c["status"], "conclusion": c["conclusion"] or None,
            "branch": c["headBranch"], "url": c["url"], "created_at": c["createdAt"]}


def _info(slug: str) -> dict:
    info = {"slug": slug, "prs": [], "prs_more": False, "issues": [], "issues_more": False, "ci": None, "error": None}
    errors = []
    for field, fn in (("prs", _prs), ("issues", _issues), ("ci", _ci)):
        try:  # one failing command keeps the data of the others
            res = fn(slug)
            if field in ("prs", "issues"):
                info[field], info[f"{field}_more"] = res
            else:
                info[field] = res
        except HTTPException as e:  # timeout etc. for this repo only
            errors.append(f"{field}: {e.detail}")
        except (RuntimeError, ValueError, KeyError, TypeError, AttributeError) as e:
            errors.append(f"{field}: {str(e) or type(e).__name__}")
    if errors:
        info["error"] = "; ".join(errors)[:1000]
    return info


def _fresh() -> bool:
    return _cache["data"] is not None and time.monotonic() - _cache["t"] < TTL


def github_info(refresh: bool = False) -> dict:
    if not refresh and _fresh():
        return _cache["data"]
    with _lock:
        if not refresh and _fresh():  # another request recomputed while we waited
            return _cache["data"]
        util.exe("gh")  # gh missing -> 503
        # Output is not echoed: it can contain account and token details.
        if util.run(["gh", "auth", "status"], timeout=TIMEOUT, env=_env()).returncode:
            raise HTTPException(503, "gh not authenticated: run `gh auth login`")
        repos = [r for r in gitrepos.last_repos() if r["github"] and SLUG_RE.match(r["github"])]
        with ThreadPoolExecutor(max_workers=6) as pool:
            infos = list(pool.map(lambda r: _info(r["github"]), repos))
        data = {r["key"]: i for r, i in zip(repos, infos)}
        _cache.update(t=time.monotonic(), data=data)
        return data
