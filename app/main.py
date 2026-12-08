"""FastAPI app: routes, host/token guards, index with injected token."""
import os
import secrets
import subprocess
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import config, docker_ctl, github, gitrepos, meta, scripts, system, util, vercel_ctl

TOKEN = secrets.token_urlsafe(32)
STATIC = config.ROOT / "static"
BAD_CMD_CHARS = set('"%&|<>^!')  # cmd.exe metacharacters (code is code.cmd -> BatBadBut)

app = FastAPI(title="Dev Command Center", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def require_token(request: Request, call_next):
    # Every /api/* call (GET too) needs the token; "/" and /static stay open so the page can load.
    path = request.url.path
    if request.method not in ("GET", "HEAD") or path == "/api" or path.startswith("/api/"):
        sent = request.headers.get("x-dcc-token", "")
        if not secrets.compare_digest(sent.encode(), TOKEN.encode()):
            return _secure(JSONResponse({"detail": "invalid token"}, status_code=403))
    return _secure(await call_next(request))


def _secure(response):
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response


# Added last = outermost: bad Host is rejected before anything else (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=STATIC, check_dir=False), name="static")


@app.get("/", response_class=HTMLResponse)
def index():
    try:
        html = (STATIC / "index.html").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(404, "static/index.html not found")
    return HTMLResponse(html.replace("__DCC_TOKEN__", TOKEN), headers={"Cache-Control": "no-store"})


@app.get("/api/system")
def api_system():
    return system.system_info()


@app.get("/api/ports")
def api_ports():
    return system.listening_ports()


@app.get("/api/repos")
def api_repos():
    return gitrepos.list_repos()


@app.post("/api/repos/fetch")
def api_repos_fetch():
    return gitrepos.list_repos(fetch=True)


@app.get("/api/meta")
def api_meta():
    return meta.all_meta()


@app.put("/api/meta/{key}")
def api_meta_put(key: str, m: meta.Meta):
    if key not in gitrepos.known_keys():
        raise HTTPException(404, "unknown project key")
    return meta.save(key, m)


@app.get("/api/github")
def api_github(refresh: int = Query(0, ge=0, le=1)):
    return github.github_info(bool(refresh))


@app.get("/api/vercel")
def api_vercel(refresh: int = Query(0, ge=0, le=1)):
    return vercel_ctl.vercel_info(bool(refresh))


class OpenRequest(BaseModel):
    path: str
    app: Literal["vscode", "explorer"]


@app.post("/api/open")
def api_open(req: OpenRequest):
    if req.app == "vscode" and BAD_CMD_CHARS & set(req.path):
        raise HTTPException(400, "path contains characters not allowed for VS Code")
    if not gitrepos.is_allowed(req.path):
        raise HTTPException(403, "path not allowed")
    if req.app == "explorer":
        try:
            os.startfile(req.path)
        except OSError as e:
            raise HTTPException(503, f"explorer could not open path: {e}")
    else:
        try:
            subprocess.Popen([util.exe("code"), req.path], creationflags=util.NO_WINDOW,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise HTTPException(503, f"code could not start: {e}")
    return {"ok": True}


@app.get("/api/docker")
def api_docker():
    return docker_ctl.containers()


@app.post("/api/docker/{cid}/{act}")
def api_docker_action(cid: str, act: str):
    docker_ctl.action(cid, act)
    return {"ok": True}


@app.get("/api/docker/{cid}/logs")
def api_docker_logs(cid: str, tail: int = Query(200, ge=1, le=2000)):
    return {"lines": docker_ctl.logs(cid, tail)}


@app.get("/api/scripts")
def api_scripts():
    return scripts.list_scripts()


@app.post("/api/scripts/{sid}/run")
def api_script_run(sid: str):
    return scripts.run_script(sid)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=config.CFG["port"])  # never bind beyond loopback
