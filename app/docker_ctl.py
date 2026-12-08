"""Docker container list / start-stop-restart / logs via the docker CLI."""
import json
import re

from fastapi import HTTPException

from app import config, util

ID_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")
ACTIONS = {"start", "stop", "restart"}
FIELDS = {"ID": "id", "Names": "name", "Image": "image", "Status": "status", "State": "state", "Ports": "ports"}


def _docker(args: list[str]):
    r = util.run(["docker", *args], timeout=config.CFG["docker_timeout"])
    if r.returncode:  # daemon down, unknown container, ...
        raise HTTPException(503, r.stderr.strip() or f"docker exit {r.returncode}")
    return r


def _check_id(cid: str) -> None:
    if not ID_RE.fullmatch(cid):
        raise HTTPException(400, "invalid container id")


def containers() -> list[dict]:
    out = []
    for line in _docker(["ps", "-a", "--no-trunc", "--format", "{{json .}}"]).stdout.splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        out.append({new: str(d.get(old, "")) for old, new in FIELDS.items()})
    return out


def action(cid: str, act: str) -> None:
    _check_id(cid)
    if act not in ACTIONS:
        raise HTTPException(400, "action must be start, stop or restart")
    _docker([act, cid])


def logs(cid: str, tail: int) -> str:
    _check_id(cid)
    r = _docker(["logs", "--tail", str(tail), cid])
    return util.tail(r.stdout + r.stderr)
