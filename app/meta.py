"""Owner-edited project meta (pins, tags, links, note, todos) in data/meta.json."""
import contextlib
import json
import logging
import os
import threading
import time
from typing import Annotated
from urllib.parse import urlparse

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from app import config

PATH = config.ROOT / "data" / "meta.json"
_lock = threading.Lock()
log = logging.getLogger(__name__)


class Link(BaseModel):
    title: str = Field(max_length=100)
    url: str = Field(max_length=2000)

    @field_validator("url")
    @classmethod
    def http_only(cls, v: str) -> str:
        try:
            u = urlparse(v)
        except ValueError:
            raise ValueError("url does not parse")
        if u.scheme.lower() not in ("http", "https") or not u.netloc:
            raise ValueError("url must be http or https")
        return v


class Todo(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    text: str = Field(min_length=1, max_length=500)
    done: bool = False


class Meta(BaseModel):
    pinned: bool = False
    tags: list[Annotated[str, Field(min_length=1, max_length=32)]] = Field(default=[], max_length=20)
    links: list[Link] = Field(default=[], max_length=20)
    note: str = Field(default="", max_length=20000)
    todos: list[Todo] = Field(default=[], max_length=200)


def _load() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be an object")
        return data
    except FileNotFoundError:
        return {}
    except ValueError as e:  # corrupt file: keep it as .bad-<timestamp> (never overwrite an older one), start empty
        bad = PATH.with_name(f"meta.json.bad-{time.strftime('%Y%m%d-%H%M%S')}")
        log.warning("meta.json unreadable (%s); moved to %s", e, bad.name)
        os.replace(PATH, bad)
        return {}


def _valid(v) -> bool:
    try:
        Meta.model_validate(v)
        return True
    except ValidationError:
        return False


def all_meta() -> dict:
    with _lock:
        return {k: v for k, v in _load().items() if _valid(v)}  # hand-edited bad entries are skipped


def save(key: str, m: Meta) -> dict:
    with _lock:
        data = _load()
        data[key] = m.model_dump()
        tmp = PATH.with_name("meta.json.tmp")
        try:
            PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, PATH)
        except OSError as e:  # disk full, file locked by another program, ...
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise HTTPException(503, f"could not save meta: {e.strerror or type(e).__name__}")
        return data[key]
