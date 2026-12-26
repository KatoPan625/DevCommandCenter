"""Load and validate config.json (fallback: config.example.json)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "port": 8765,
    "scan_roots": [],
    "scan_depth": 2,
    "git_timeout": 15,
    "fetch_timeout": 60,
    "docker_timeout": 30,
    "scripts": [],
}


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(f"config: {msg}")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_pos_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def load(root: Path = ROOT) -> dict:
    path = root / "config.json"
    if not path.exists():
        path = root / "config.example.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:  # bad JSON or not UTF-8
        raise ValueError(f"config: {path.name}: {exc}") from exc
    _check(isinstance(data, dict), "top level must be an object")
    cfg = {**DEFAULTS, **data}

    _check(_is_int(cfg["port"]) and 1 <= cfg["port"] <= 65535, "port must be 1..65535")
    _check(isinstance(cfg["scan_roots"], list) and all(isinstance(r, str) for r in cfg["scan_roots"]),
           "scan_roots must be a list of strings")
    _check(_is_int(cfg["scan_depth"]) and cfg["scan_depth"] >= 1, "scan_depth must be an int >= 1")
    for key in ("git_timeout", "fetch_timeout", "docker_timeout"):
        _check(_is_pos_num(cfg[key]), f"{key} must be a positive number")

    _check(isinstance(cfg["scripts"], list), "scripts must be a list")
    ids = set()
    for s in cfg["scripts"]:
        _check(isinstance(s, dict), "each script must be an object")
        s.setdefault("cwd", ".")
        s.setdefault("timeout", 60)
        _check(isinstance(s.get("id"), str) and s["id"] and s["id"] not in ids, "script id must be a unique string")
        ids.add(s["id"])
        _check(isinstance(s.get("name"), str), f"script {s['id']}: name must be a string")
        _check(isinstance(s.get("cmd"), list) and s["cmd"] and all(isinstance(a, str) for a in s["cmd"]),
               f"script {s['id']}: cmd must be a non-empty list of strings")
        _check(isinstance(s["cwd"], str), f"script {s['id']}: cwd must be a string")
        _check(_is_pos_num(s["timeout"]), f"script {s['id']}: timeout must be a positive number")
    return cfg


CFG = load()
