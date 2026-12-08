# Dev Command Center v2 — Brief (Projects, GitHub, Vercel, Notes/TODO)

Builds on the existing app (see docs/BRIEF.md, all v1 rules still apply: token on all /api/*, Host allowlist,
CSP `default-src 'self'; frame-ancestors 'none'`, no shell=True, single `util.run` helper, textContent only,
137 existing tests must keep passing).

Owner goal: one place to *look at* the things they check often, mainly their projects.

## Verified environment (2026-12-08)
- `gh` 2.101.0, logged in (keyring). `gh pr list --json <fields>`, `gh issue list --json`, `gh run list --json` exist.
- `vercel` CLI 65.12.1, logged in. `vercel list --json -n 3` run with cwd = a linked repo returns
  `{"contextName":..., "deployments":[{"id","url","name","state","target","createdAt"(ms epoch),"ready",...}]}`.
  Linked repos contain `.vercel/project.json` (e.g. `D:\Projects\Intelligent Document Processing`, `D:\Projects\TienTro`).
- On Windows `vercel` resolves to `vercel.cmd` via shutil.which; all its args are constants (no user input), cwd is the repo path.

## Concepts
- A **project** = a scanned git repo (existing `/api/repos` item). Identified by `key` = first 16 hex chars of
  sha256 of `normcase(realpath(path))`. Keys are only valid for repos in the current scan cache.
- **Meta** (owner-edited, stored locally): `pinned`, `tags`, `links`, `note`, `todos`.
  Stored in `data/meta.json` under the project root (add `data/` to .gitignore). Atomic write (temp file + `os.replace`),
  guarded by a `threading.Lock`. Missing/corrupt file → start empty (rename corrupt file to `meta.json.bad`, log it).

## API contract additions (token required like all /api/*)
1. `/api/repos` and `/api/repos/fetch` items gain (additive): `key: str`, `github: str|null` (slug `owner/repo` parsed from
   `git remote get-url origin` — https or ssh form, `.git` stripped; only github.com), `vercel_linked: bool`
   (`.vercel/project.json` exists). Remote URL must never be returned raw (may contain credentials).
2. `GET /api/meta` → `{ "<key>": Meta }` for all stored keys.
   `PUT /api/meta/{key}` body `Meta` → saved `Meta`. 404 if key not in current repo cache. 422 on validation errors.
   ```
   Meta = { "pinned": bool, "tags": [str], "links": [{"title": str, "url": str}],
            "note": str, "todos": [{"id": str, "text": str, "done": bool}] }
   ```
   Limits: tags ≤ 20, each 1–32 chars; links ≤ 20, title ≤ 100, url must parse with scheme http/https and ≤ 2000 chars;
   note ≤ 20000 chars; todos ≤ 200, text 1–500 chars, id 1–40 chars `[A-Za-z0-9_-]`.
3. `GET /api/github?refresh=0|1` → `{ "<key>": GitHubInfo }` for every repo with a github slug.
   Parallel (ThreadPoolExecutor ≤ 6), whole result cached 180 s (refresh=1 bypasses). Per-repo failure → that entry has `error`.
   gh missing → 503. gh not authenticated (non-zero exit mentioning auth/login) → 503 with detail.
   ```
   GitHubInfo = { "slug": str,
     "prs":    [{"number": int, "title": str, "url": str, "is_draft": bool, "author": str, "updated_at": str}],
     "issues": [{"number": int, "title": str, "url": str, "updated_at": str}],
     "ci": {"workflow": str, "status": str, "conclusion": str|null, "branch": str, "url": str, "created_at": str} | null,
     "error": str|null }
   ```
   Commands (list args, `-R <slug>`, limits): `gh pr list -R s --state open --limit 20 --json number,title,url,isDraft,author,updatedAt`,
   `gh issue list -R s --state open --limit 20 --json number,title,url,updatedAt`,
   `gh run list -R s --limit 1 --json workflowName,status,conclusion,headBranch,url,createdAt`.
   Slug must match `^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$` before use. Env: `GH_PROMPT_DISABLED=1`, `NO_COLOR=1`.
   Truncate titles to 300 chars.
4. `GET /api/vercel?refresh=0|1` → `{ "<key>": VercelInfo }` for repos with `vercel_linked`. Cache 180 s. Sequential or ≤ 3 parallel.
   Command: `vercel list --json -n 3` with cwd = repo path, timeout 45 s, env `CI=1`, `NO_COLOR=1`. Parse JSON from stdout
   (tolerate leading non-JSON lines: parse from first `{`). vercel missing → 503.
   ```
   VercelInfo = { "project": str|null,   // from .vercel/project.json "projectName" if present else deployments[0].name
     "deployments": [{"url": str, "state": str, "target": str|null, "created_at": str /*ISO*/}],
     "error": str|null }
   ```
   `url` returned as `https://<url>`.

## Frontend
- Two tabs in the header: **Projects** (default) and **System** (existing System/Docker/Ports/Scripts panels unchanged).
  The old Repos table may stay inside System or be removed — Projects replaces it as the main view.
- Projects tab: search box, tag filter chips, "only dirty", "Refresh GitHub/Vercel" button. Card grid, pinned first, then by last commit date.
  Each card: name, type badge, branch, dirty/changed, ↑ahead ↓behind, last commit subject + relative date,
  GitHub: open PR count, issue count, CI badge (success/failure/in_progress) linking to run; Vercel: latest deployment state + target + link;
  TODO progress `done/total`; note first line; tags; buttons: ★ pin, Edit, VS Code, Explorer.
- Edit opens a `<dialog>`: tags (comma separated), links (title + url rows), note (textarea, plain text), todos (add/check/delete).
  Save → `PUT /api/meta/{key}`. Card detail (expand or dialog) lists PRs/issues with links.
- Links: only set `href` when `new URL(u).protocol` is `http:` or `https:`; `rel="noopener noreferrer"`, `target="_blank"`.
- Polling: repos 30 s (existing), meta loaded once + after save, github/vercel every 180 s and on Refresh. One in-flight per source.
- 503 for github/vercel → small "GitHub unavailable: <detail>" note, rest of the page works.
- All server data via textContent/createElement. No libraries, no inline scripts/styles (CSP).

## Acceptance criteria (v2)
A1. Repo items include `key` (16 hex), `github` slug or null, `vercel_linked`; no raw remote URL in any response.
A2. GitHub slug parsing: `https://github.com/o/r.git`, `git@github.com:o/r.git`, `https://user:tok@github.com/o/r` → `o/r`; gitlab/others → null.
A3. `PUT /api/meta/{key}` persists to data/meta.json and `GET /api/meta` returns it; unknown key → 404; over-limit fields → 422; `javascript:` url → 422.
A4. Meta survives a corrupt meta.json (starts empty, `.bad` file kept).
A5. `/api/github` returns the shape above using mocked `util.run`; per-repo failure isolated in `error`; gh missing → 503; cached (second call no subprocess) unless refresh=1.
A6. `/api/vercel` same guarantees; parses output with leading junk lines; createdAt ms → ISO.
A7. All 137 existing tests still pass; new tests cover A1–A6; no shell=True.
A8. UI: Projects tab is default, cards render real data, edit dialog saves, links only http/https, System tab still works; no console errors under CSP.
