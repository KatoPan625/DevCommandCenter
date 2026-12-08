"""CPU / RAM / disk / uptime / listening ports via psutil."""
import time
from concurrent.futures import ThreadPoolExecutor

import psutil
from fastapi import HTTPException


def _cpu() -> tuple[float, list[float]]:
    return psutil.cpu_percent(None), psutil.cpu_percent(None, percpu=True)


# psutil 7.2 keeps the cpu_percent(None) baseline per thread id, and the first call returns 0.0.
# Sample on one dedicated thread so the baseline persists across requests; prime it now.
_cpu_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cpu")
_cpu_thread.submit(_cpu).result()


def system_info() -> dict:
    cpu, per_core = _cpu_thread.submit(_cpu).result()
    vm = psutil.virtual_memory()
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:  # includes PermissionError (e.g. empty card reader)
            continue
        disks.append({"mountpoint": part.mountpoint, "total": u.total, "used": u.used,
                      "free": u.free, "percent": float(u.percent)})
    return {
        "cpu_percent": float(cpu),
        "per_core": [float(p) for p in per_core],
        "ram": {"total": vm.total, "used": vm.used, "available": vm.available, "percent": float(vm.percent)},
        "disks": disks,
        "uptime_seconds": int(time.time() - psutil.boot_time()),
    }


def _process_name(pid):
    if pid is None:
        return None
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def listening_ports() -> list[dict]:
    try:
        conns = psutil.net_connections(kind="tcp")
    except psutil.AccessDenied:
        raise HTTPException(503, "access denied listing connections")
    seen, out = set(), []
    for c in conns:
        if c.status != psutil.CONN_LISTEN or not c.laddr:
            continue
        key = (c.laddr.ip, c.laddr.port, c.pid)
        if key in seen:
            continue
        seen.add(key)
        out.append({"port": c.laddr.port, "pid": c.pid, "process": _process_name(c.pid), "address": c.laddr.ip})
    return sorted(out, key=lambda p: (p["port"], p["address"]))
