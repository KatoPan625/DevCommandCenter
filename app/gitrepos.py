"""Scan for git repos and read their status. Never modifies git config."""
import hashlib
import os
import re
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

from app import config, projects, util

SKIP_DIRS = {".git", "node_modules", ".venv"}
FETCH_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
# Neutralize repo-local config that can execute commands (repos are only semi-trusted).
SAFE = ["-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", f"core.hooksPath={os.devnull}",
        "--no-optional-locks"]
FETCH_SAFE = ["-c", "core.sshCommand=ssh", "-c", "credential.helper=", "-c", "protocol.file.allow=never"]
# https://[user[:tok]@]github.com/o/r[.git], ssh://git@github.com/o/r.git, git@github.com:o/r.git
GITHUB_RE = re.compile(r"(?:(?:https|ssh)://(?:[^@/\s]+@)?github\.com/|git@github\.com:)"
                       r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?", re.IGNORECASE)
CRED_RE = re.compile(r"://[^/@\s]+@")

# normcase(realpath) of every repo found by the last scan; /api/open only accepts these.
_cache: set[str] = set()
# Result of the last list_repos(); reused by /api/github and /api/vercel.
_last: list[dict] = []


def _key(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def repo_key(path: str) -> str:
    """Stable project id: first 16 hex chars of sha256(normcase(realpath(path)))."""
    return hashlib.sha256(_key(path).encode("utf-8")).hexdigest()[:16]


def known_keys() -> set[str]:
    if not _cache:
        scan()
    return {hashlib.sha256(k.encode("utf-8")).hexdigest()[:16] for k in _cache}


def github_slug(url: str) -> str | None:
    """owner/repo for a github.com remote URL, else None. The URL itself is never returned."""
    m = GITHUB_RE.fullmatch(url.strip())
    return m.group(1) if m else None


def _git(path: str, *args: str, extra: list[str] = ()) -> list[str]:
    return ["git", *SAFE, *extra, "-C", path, *args]


def _redact(text: str) -> str:
    """Hide credentials of remote URLs (https://user:tok@host) that git may echo in stderr."""
    return CRED_RE.sub("://***@", text)


def _no_filters(path: str, timeout: float) -> list[str]:
    """-c overrides that disable every filter driver in the repo config (clean/process run during status)."""
    r = util.run(_git(path, "config", "-z", "--name-only", "--get-regexp", r"^filter\."), timeout=timeout)
    names = {n[len("filter."):n.rfind(".")] for n in r.stdout.split("\0")
             if n.startswith("filter.") and n.count(".") >= 2} if r.returncode == 0 else set()
    return [a for n in sorted(names) for k in ("clean=", "smudge=", "process=", "required=false")
            for a in ("-c", f"filter.{n}.{k}")]


def _is_repo(path: str) -> bool:
    return os.path.exists(os.path.join(path, ".git"))  # .git may be a dir or a file (worktree)


def scan() -> list[str]:
    global _cache
    found: list[str] = []

    def walk(d: str, level: int) -> None:
        try:
            entries = list(os.scandir(d))
        except OSError:  # PermissionError, vanished dir
            return
        for e in entries:
            try:
                if (e.name in SKIP_DIRS or e.is_symlink() or e.is_junction()
                        or not e.is_dir(follow_symlinks=False)):
                    continue
            except OSError:
                continue
            if _is_repo(e.path):
                found.append(e.path)
            elif level < config.CFG["scan_depth"]:
                walk(e.path, level + 1)

    for root in config.CFG["scan_roots"]:
        if _is_repo(root):
            found.append(root)
        else:
            walk(root, 1)
    unique = {}
    for p in found:  # nested scan_roots can find the same repo twice
        unique.setdefault(_key(p), p)
    _cache = set(unique)  # atomic swap: concurrent is_allowed never sees a half-built set
    return list(unique.values())


def is_allowed(path: str) -> bool:
    if not _cache:
        scan()
    return _key(path) in _cache


def parse_status(out: str) -> dict:
    """Parse `git status --porcelain=v2 --branch` output."""
    branch, ahead, behind, changed = None, None, None, 0
    for line in out.splitlines():
        if line.startswith("# branch.head "):
            branch = line[len("# branch.head "):]  # literally "(detached)" when detached
        elif line.startswith("# branch.ab "):
            a, b = line[len("# branch.ab "):].split()
            ahead, behind = int(a), -int(b)  # "+A -B"
        elif line and not line.startswith("#"):
            changed += 1
    return {"branch": branch, "ahead": ahead, "behind": behind, "changed": changed, "dirty": changed > 0}


def repo_info(path: str, fetch: bool = False) -> dict:
    info = {"name": os.path.basename(path.rstrip("\\/")) or path, "path": path, "branch": None,
            "dirty": False, "changed": 0, "ahead": None, "behind": None, "last_commit": None,
            **projects.detect(path), "error": None, "key": repo_key(path), "github": None,
            "vercel_linked": os.path.isfile(os.path.join(path, ".vercel", "project.json"))}
    git_timeout = config.CFG["git_timeout"]
    errors = []
    if fetch:
        try:
            r = util.run(_git(path, "fetch", "--all", "--prune", extra=FETCH_SAFE),
                         timeout=config.CFG["fetch_timeout"], env={**os.environ, **FETCH_ENV})
            if r.returncode:
                errors.append("fetch: " + (r.stderr.strip() or f"exit {r.returncode}"))
        except HTTPException as e:  # fetch failure must not hide local status
            errors.append("fetch: " + str(e.detail))
    try:
        # --ignore-submodules=dirty: never run status inside submodules (their config is not neutralized)
        r = util.run(_git(path, "status", "--porcelain=v2", "--branch", "--ignore-submodules=dirty",
                          extra=_no_filters(path, git_timeout)), timeout=git_timeout)
        if r.returncode:
            # e.g. "detected dubious ownership"; reported, never auto-fixed
            errors.append(r.stderr.strip() or f"git status exit {r.returncode}")
        else:
            info.update(parse_status(r.stdout))
            r = util.run(_git(path, "log", "-1", "--format=%h%x1f%s%x1f%cI"), timeout=git_timeout)
            parts = r.stdout.rstrip("\r\n").split("\x1f")
            if r.returncode == 0 and len(parts) == 3:  # fails on (initial) repos -> stays None
                parts[1] = parts[1][:500]
                info["last_commit"] = dict(zip(("hash", "subject", "date"), parts))
    except HTTPException as e:  # timeout for this repo only
        errors.append(str(e.detail))
    except ValueError as e:  # unexpected porcelain output
        errors.append(f"git status parse error: {e}")
    try:  # independent of status: a broken work tree still has a remote
        r = util.run(_git(path, "remote", "get-url", "origin"), timeout=git_timeout)
        if r.returncode == 0:  # no origin -> github stays None
            info["github"] = github_slug(r.stdout)
    except HTTPException as e:
        errors.append(str(e.detail))
    if errors:
        info["error"] = _redact("; ".join(errors))[:1000]
    return info


def list_repos(fetch: bool = False) -> list[dict]:
    global _last
    util.exe("git")  # git missing -> 503 for the whole list
    paths = scan()
    with ThreadPoolExecutor(max_workers=8) as pool:
        repos = list(pool.map(lambda p: repo_info(p, fetch), paths))
    _last = sorted(repos, key=lambda r: r["name"].lower())
    return _last


def last_repos() -> list[dict]:
    """The last list_repos() result; scans only when there is none yet."""
    return _last or list_repos()
