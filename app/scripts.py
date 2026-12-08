"""Run whitelisted scripts from config (cmd is never exposed to the client)."""
import time

from fastapi import HTTPException

from app import config, util


def list_scripts() -> list[dict]:
    return [{"id": s["id"], "name": s["name"], "cwd": s["cwd"]} for s in config.CFG["scripts"]]


def run_script(sid: str) -> dict:
    s = next((s for s in config.CFG["scripts"] if s["id"] == sid), None)
    if s is None:
        raise HTTPException(404, "unknown script id")
    start = time.perf_counter()
    r = util.run(s["cmd"], cwd=config.ROOT / s["cwd"], timeout=s["timeout"])  # relative cwd = project root
    return {"exit_code": r.returncode, "stdout": util.tail(r.stdout), "stderr": util.tail(r.stderr),
            "duration": round(time.perf_counter() - start, 3)}
