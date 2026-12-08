# Dev Command Center — Build Brief

Local dashboard (FastAPI + vanilla JS) on 127.0.0.1. Windows 11, Python 3.13.15, git 2.55, Docker 29.9.3.
Project root: `D:\Projects\DevCommandCenter`. Venv: `.venv`.

## Layout
- `app/__init__.py`, `app/main.py` (app, middleware, routes, `GET /` token injection, mount `/static`, `python -m app.main` runs uvicorn on 127.0.0.1:cfg.port)
- `app/config.py` (load `config.json`, fallback `config.example.json`, validate; single subprocess helper `run()` may live here or `app/util.py`)
- `app/system.py` (psutil: cpu/ram/disk/uptime/ports)
- `app/gitrepos.py` (scan, porcelain v2 parse, parallel status/fetch, cache of valid paths)
- `app/projects.py` (project type, has_venv, has_node_modules)
- `app/docker_ctl.py`, `app/scripts.py`
- `static/index.html`, `static/app.js`, `static/style.css`
- `config.example.json`, `requirements.txt`, `README.md`, `.gitignore` (`config.json`, `.venv/`, `__pycache__/`), `tests/`

## Pinned versions
`fastapi==0.165.2`, `uvicorn==0.56.0`, `psutil==7.2.2`, `httpx==0.29.0`, `pytest==9.2.0`

## Verified facts / pitfalls
- TestClient needs httpx. Default base_url is `http://testserver` → tests must use `TestClient(app, base_url="http://127.0.0.1:8765")`.
- Use Starlette `TrustedHostMiddleware(allowed_hosts=["127.0.0.1","localhost"])` (rejects with 400 "Invalid host header"; host compared without port — verify in test).
- `psutil.cpu_percent(None)` first call returns meaningless 0.0 → prime both `cpu_percent(None)` and `cpu_percent(None, percpu=True)` at startup.
- Use `virtual_memory()` (not `memory_physical`, absent in 7.2.2). Compare connection status with `psutil.CONN_LISTEN`. `pid` may be None. `Process(pid).name()` may raise NoSuchProcess/AccessDenied.
- `git status --porcelain=v2 --branch` headers: `# branch.oid <c>|(initial)`, `# branch.head <b>|(detached)`, `# branch.upstream <u>` (optional), `# branch.ab +A -B` (only with upstream present locally). Entries start with `1 `, `2 `, `u `, `? `.
- `docker ps -a --no-trunc --format "{{json .}}"` → one JSON per line, keys `ID, Names, Image, Status, State, Ports, ...`.
- Windows: force `encoding="utf-8", errors="replace"` on subprocess; `creationflags=CREATE_NO_WINDOW`; resolve exe via `shutil.which` (`code` → `code.cmd`, `npm` → `npm.cmd`).

## Backend design
- `TOKEN = secrets.token_urlsafe(32)` at import. HTTP middleware: any non-GET/HEAD request or any `/api/*` request (GET included) without `X-DCC-Token` matching (`secrets.compare_digest`) → `JSONResponse({"detail":"invalid token"}, 403)`. No CORS middleware.
- `GET /`: read `static/index.html`, replace `__DCC_TOKEN__`, `HTMLResponse` + `Cache-Control: no-store`.
- Endpoints are plain `def` (threadpool).
- Errors: `HTTPException` → `{"detail": str}`. 400 bad input, 403 token/path not allowed, 404 unknown id, 422 pydantic, 503 git/docker missing or daemon down, 504 timeout.
- Single helper `run(args, cwd=None, timeout=..., env=None)`: `shutil.which(args[0])` → None raises Unavailable (→503); `subprocess.run(..., capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=..., creationflags=CREATE_NO_WINDOW on nt, shell=False)`; catch FileNotFoundError (→503), TimeoutExpired (→504). Never `shell=True`.
- Git: scan roots with `os.scandir` up to `scan_depth` (default 2); dir containing `.git` (dir or file) is a repo; don't descend into repos, `node_modules`, `.venv`; ignore PermissionError. Status via `git -C <p> status --porcelain=v2 --branch`: `changed` = non-`#` lines, `dirty = changed>0`, ahead/behind int or None, branch = head or "(detached)". Last commit: `git -C <p> log -1 --format=%h%x1f%s%x1f%cI` → `{hash, subject, date}` or None. ThreadPoolExecutor(~8). Per-repo errors into `error` field (e.g. "dubious ownership"), never fail whole list; do NOT modify git config. Fetch: `git -C <p> fetch --all --prune`, timeout `fetch_timeout`, env adds `GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`. Cache set of `normcase(realpath)` of last scan; rescan if empty.
- Projects: `package.json`→node; `pyproject.toml`/`requirements.txt`/`setup.py`→python; `Cargo.toml`→rust; `go.mod`→go; `pom.xml`/`build.gradle*`→java; `*.sln`/`*.csproj`→dotnet; else "unknown". `has_venv` = `.venv` or `venv` dir.
- Open: body `{path: str, app: Literal["vscode","explorer"]}`; path not in repo cache → 403. explorer → `os.startfile(path)`. vscode → reject path containing any of `"%&|<>^!` with 400 (cmd.exe/BatBadBut), then `Popen([which("code"), path], creationflags=CREATE_NO_WINDOW)` without waiting; code missing → 503.
- Docker: list as above, map `ID→id, Names→name, Image→image, Status→status, State→state, Ports→ports`; nonzero exit → 503 with stderr. Action: id `re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")` else 400; action in {start,stop,restart} else 400; timeout `docker_timeout`. Logs: `tail: int = Query(200, ge=1, le=2000)`, `docker logs --tail n id`, return stdout+stderr.
- Scripts: config entry `{"id","name","cmd":[str,...],"cwd","timeout"}`; cmd must be a list (validate at load). Resolve cmd[0] via which. Unknown id → 404. Truncate stdout/stderr to last 64KB. `duration` float seconds (perf_counter). Timeout → 504.
- System: `disks` from `disk_partitions(all=False)` skipping OSError/PermissionError; `uptime_seconds = int(time.time() - boot_time())`.
- Ports: `net_connections(kind="tcp")` filter LISTEN, dedupe (address, port, pid); AccessDenied on whole call → 503.
- Config example: `{"port": 8765, "scan_roots": ["D:\\Projects"], "scan_depth": 2, "git_timeout": 15, "fetch_timeout": 60, "docker_timeout": 30, "scripts": [{"id":"git-version","name":"Git version","cmd":["git","--version"],"cwd":".","timeout":10}, ...]}`. Host always forced to 127.0.0.1.

## API contract (both devs must honor exactly)
- `GET /api/system` → `{"cpu_percent": float, "per_core": [float], "ram": {"total": int, "used": int, "available": int, "percent": float}, "disks": [{"mountpoint": str, "total": int, "used": int, "free": int, "percent": float}], "uptime_seconds": int}`
- `GET /api/ports` → `[{"port": int, "pid": int|null, "process": str|null, "address": str}]`
- `GET /api/repos`, `POST /api/repos/fetch` → `[{"name": str, "path": str, "branch": str|null, "dirty": bool, "changed": int, "ahead": int|null, "behind": int|null, "last_commit": {"hash": str, "subject": str, "date": str}|null, "project_type": str, "has_venv": bool, "has_node_modules": bool, "error": str|null}]`
- `POST /api/open` body `{"path": str, "app": "vscode"|"explorer"}` → `{"ok": true}`
- `GET /api/docker` → `[{"id": str, "name": str, "image": str, "status": str, "state": str, "ports": str}]`
- `POST /api/docker/{id}/{action}` → `{"ok": true}`
- `GET /api/docker/{id}/logs?tail=200` → `{"lines": str}`
- `GET /api/scripts` → `[{"id": str, "name": str, "cwd": str}]` (never expose cmd)
- `POST /api/scripts/{id}/run` → `{"exit_code": int, "stdout": str, "stderr": str, "duration": float}`
- Errors `{"detail": str}` (422 default FastAPI list). Token header `X-DCC-Token`; HTML placeholder `__DCC_TOKEN__`.

## Frontend design
- `<meta name="dcc-token" content="__DCC_TOKEN__">`; load `/static/app.js`, `/static/style.css`.
- Every POST sends `X-DCC-Token` + `Content-Type: application/json`. 403 → banner "Server restarted, reload page".
- Refresh: system 3s, ports + docker 10s, repos 30s; max one in-flight request per panel.
- 503 / network error → panel shows "unavailable" + detail; 504 → "timeout"; other panels keep working.
- Server text only via `textContent` (never innerHTML with server data).
- Panels: System (CPU total + per-core bars, RAM, disks, uptime), Repos/Projects (table: name, type, branch, dirty/changed, ahead/behind, last commit, venv/node_modules badges, error, buttons VS Code/Explorer; "Fetch all" button disabled while running; filter box), Docker (start/stop/restart enabled by state, logs in `<pre>`), Ports (filter box), Scripts (Run, show exit_code/duration/stdout/stderr). No external libraries, no CDN.

## Acceptance criteria
1. Listens only on 127.0.0.1. `GET /` with Host `127.0.0.1:8765` or `localhost:8765` → 200; Host `evil.com` or `testserver` → 400.
2. `GET /` HTML contains the token, not `__DCC_TOKEN__`, and has `Cache-Control: no-store`.
3. Any POST and any `/api/*` request (GET included) missing/wrong `X-DCC-Token` → 403 `{"detail":...}`; correct token reaches handler. `GET /` and `/static/*` need no token. Every response has `X-Frame-Options: DENY` and `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'`.
4. `/api/system` has all keys with the types above.
5. `/api/ports` returns the shape and doesn't crash on system processes.
6. `/api/repos` returns contract fields + `error`; ahead/behind null without upstream.
7. Porcelain v2 parser unit tests: with ab; no upstream; detached; (initial); entries 1/2/u/?.
8. `/api/open`: path not in repos → 403; app not vscode|explorer → 422; vscode path containing `&` → 400.
9. Docker id `../x`, `-rm`, `a;b` → 400; action outside whitelist → 400 or 404; `tail=0` / `tail=99999` → 422.
10. `shutil.which` → None for docker/git (monkeypatch) → 503 `{"detail":...}`, no crash.
11. Subprocess `TimeoutExpired` → 504.
12. Unknown script id → 404; valid script → `{exit_code, stdout, stderr, duration}`.
13. No `shell=True` in `app/`.
14. Without `config.json`, `config.example.json` is loaded.
15. UI shows "unavailable" on docker panel when 503; other panels keep refreshing.
16. UI uses `textContent` for server data.

## Test command
`D:\Projects\DevCommandCenter\.venv\Scripts\python.exe -m pytest -q` — TestClient with base_url `http://127.0.0.1:8765`, monkeypatch the subprocess helper; no real git/docker calls in tests.
