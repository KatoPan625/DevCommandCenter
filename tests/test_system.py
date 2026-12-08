"""Criteria 4, 5 (real psutil reads, no subprocess)."""
from collections import namedtuple

import psutil

from app import system


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# 4
def test_system_shape(client):
    r = client.get("/api/system")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"cpu_percent", "per_core", "ram", "disks", "uptime_seconds"}
    assert _num(d["cpu_percent"])
    assert isinstance(d["per_core"], list) and d["per_core"] and all(_num(x) for x in d["per_core"])
    assert set(d["ram"]) == {"total", "used", "available", "percent"}
    for k in ("total", "used", "available"):
        assert isinstance(d["ram"][k], int)
    assert _num(d["ram"]["percent"])
    assert isinstance(d["disks"], list) and d["disks"]
    for disk in d["disks"]:
        assert set(disk) == {"mountpoint", "total", "used", "free", "percent"}
        assert isinstance(disk["mountpoint"], str)
        assert all(isinstance(disk[k], int) for k in ("total", "used", "free"))
        assert _num(disk["percent"])
    assert isinstance(d["uptime_seconds"], int) and d["uptime_seconds"] > 0


def test_system_skips_unreadable_disk(monkeypatch):
    Part = namedtuple("Part", "mountpoint")
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: [Part("Z:\\"), Part("C:\\")])
    real = psutil.disk_usage

    def usage(mp):
        if mp == "Z:\\":
            raise PermissionError("no media")
        return real(mp)

    monkeypatch.setattr(psutil, "disk_usage", usage)
    disks = system.system_info()["disks"]
    assert [d["mountpoint"] for d in disks] == ["C:\\"]


# 5
def test_ports_shape_real(client):
    r = client.get("/api/ports")
    assert r.status_code == 200
    for p in r.json():
        assert set(p) == {"port", "pid", "process", "address"}
        assert isinstance(p["port"], int)
        assert p["pid"] is None or isinstance(p["pid"], int)
        assert p["process"] is None or isinstance(p["process"], str)
        assert isinstance(p["address"], str)


Addr = namedtuple("Addr", "ip port")
Conn = namedtuple("Conn", "laddr status pid")


def test_ports_system_processes_and_dedupe(client, monkeypatch):
    conns = [
        Conn(Addr("0.0.0.0", 445), psutil.CONN_LISTEN, 4),        # System -> AccessDenied
        Conn(Addr("0.0.0.0", 445), psutil.CONN_LISTEN, 4),        # duplicate
        Conn(Addr("127.0.0.1", 9000), psutil.CONN_LISTEN, None),  # pid None
        Conn(Addr("127.0.0.1", 9001), psutil.CONN_LISTEN, 99999),  # vanished
        Conn(Addr("127.0.0.1", 5555), "ESTABLISHED", 1),           # not listening
        Conn((), psutil.CONN_LISTEN, 1),                            # empty laddr
    ]
    monkeypatch.setattr(psutil, "net_connections", lambda kind="tcp": conns)

    class P:
        def __init__(self, pid):
            if pid == 4:
                raise psutil.AccessDenied(pid)
            raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(psutil, "Process", P)
    r = client.get("/api/ports")
    assert r.status_code == 200
    assert r.json() == [
        {"port": 445, "pid": 4, "process": None, "address": "0.0.0.0"},
        {"port": 9000, "pid": None, "process": None, "address": "127.0.0.1"},
        {"port": 9001, "pid": 99999, "process": None, "address": "127.0.0.1"},
    ]


def test_ports_access_denied_503(client, monkeypatch):
    def deny(kind="tcp"):
        raise psutil.AccessDenied()

    monkeypatch.setattr(psutil, "net_connections", deny)
    r = client.get("/api/ports")
    assert r.status_code == 503
    assert "detail" in r.json()
