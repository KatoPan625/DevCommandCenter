# Dev Command Center

Local dashboard (FastAPI + vanilla JS) for system stats, git repos, Docker containers, listening ports and whitelisted scripts. Windows 11, Python 3.13.

## Setup

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item config.example.json config.json   # optional; edit to taste
```

## Run

```powershell
.venv\Scripts\python -m app.main
```

Open http://127.0.0.1:8765/ (or http://localhost:8765/).

## Config

`config.json` (git-ignored) is loaded if present, otherwise `config.example.json`. Invalid config stops startup with a `config: ...` error.

| Key | Meaning |
|-----|---------|
| `port` | Listen port (host is always 127.0.0.1) |
| `scan_roots` | Folders scanned for git repos |
| `scan_depth` | Folder levels below each root to scan (default 2) |
| `git_timeout`, `fetch_timeout`, `docker_timeout` | Seconds |
| `scripts` | `[{"id", "name", "cmd": ["exe", "arg", ...], "cwd", "timeout"}]`; `cmd` must be a list, relative `cwd` is relative to the project root |

## Projects: meta, GitHub, Vercel

- Pins, tags, links, note and TODOs per repo are stored in `data/meta.json` (git-ignored). A corrupt file is renamed to `meta.json.bad-<YYYYMMDD-HHMMSS>` and the app starts empty; single invalid entries are skipped. A failed write returns 503.
- GitHub info (open PRs, issues, latest CI run) uses the `gh` CLI (`gh auth login` first; checked once with `gh auth status`, 503 if not logged in); only `github.com` `origin` remotes are used. The remote URL itself is never sent to the browser.
- Vercel info uses the `vercel` CLI (`vercel login` first) for repos containing `.vercel/project.json`.
- GitHub and Vercel results are cached for 180 s; the Refresh button bypasses the cache. Both reuse the repo list from the last `/api/repos` load (no rescan), so a newly added remote shows up after the repo list is reloaded.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

## Security notes

- Binds to 127.0.0.1 only. `Host` header must be `127.0.0.1` or `localhost` (blocks DNS rebinding).
- A random token is generated at each start and injected into the page; every `/api/*` request (GET included) and every POST needs it in `X-DCC-Token`. After a server restart, reload the page.
- Responses carry `X-Frame-Options: DENY` and `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'`.
- Repos under `scan_roots` are treated as semi-trusted: git runs with `core.fsmonitor=false`, `log.showSignature=false`, `core.hooksPath` set to the null device and `--no-optional-locks`; fetch also forces `core.sshCommand=ssh`, an empty `credential.helper` and `protocol.file.allow=never`. Before `git status`, every `filter.<name>` driver in the repo config is disabled with `-c` (clean/smudge/process empty, required=false), and submodule work trees are not scanned (`--ignore-submodules=dirty`). Credentials in remote URLs (`://user:pass@`) are masked in git errors. `vercel` runs with `NoDefaultCurrentDirectoryInExePath=1` so `vercel.cmd` cannot pick up a `node.exe`/`node.cmd` from the repo folder. Symlinks and junctions are not followed while scanning. Other repo-local config is still read, so only point `scan_roots` at code you would open yourself.
- No CORS headers are sent, so other sites cannot read responses.
- Commands run without a shell. Scripts only run what is in your config; the API never returns `cmd`.
- "Open in VS Code / Explorer" only accepts paths of scanned repos; VS Code rejects paths containing `"%&|<>^!`.
- Git config is never changed (only read, to list filter drivers). Repos with "dubious ownership" show the git error instead.
- Scripts run with your user rights: only put commands you trust in `config.json`.
