"""Live data sources: GPU, Ollama/llama-server, Docker containers, Open WebUI database."""
import datetime as dt
import sqlite3
import subprocess
import time

import docker
import httpx

from . import logic
from .config import settings

_docker = None


def dk():
    global _docker
    if _docker is None:
        _docker = docker.from_env()
    return _docker


# --- GPU ---------------------------------------------------------------------
def gpu():
    fields = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,power.limit,fan.speed"
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout.strip().splitlines()[0]
        p = [x.strip() for x in out.split(",")]

        def num(x):
            try:
                return float(x)
            except ValueError:
                return None
        return {"ok": True, "name": p[0], "util": num(p[1]), "mem_used_gb": round(num(p[2]) / 1024, 1),
                "mem_total_gb": round(num(p[3]) / 1024, 1), "temp": num(p[4]), "power": num(p[5]),
                "power_limit": num(p[6]), "fan": num(p[7])}
    except Exception as e:  # nvidia-smi missing / error
        return {"ok": False, "error": str(e)[:200]}


# --- Ollama ------------------------------------------------------------------
_port_cache = {"port": None, "ts": 0}


def _exec(container, cmd, timeout=5):
    c = dk().containers.get(container)
    res = c.exec_run(cmd, demux=False)
    return res.exit_code, res.output or b""


def llama_port():
    if _port_cache["port"] and time.time() - _port_cache["ts"] < 30:
        return _port_cache["port"]
    top = dk().containers.get(settings.ollama_container).top(ps_args="-eo pid,args")
    port = None
    for proc in top.get("Processes") or []:
        args = proc[-1]
        if "llama-server" in args:
            port = logic.port_from_args(args)
    _port_cache.update(port=port, ts=time.time())
    return port


def _bash_http(port, path, method="GET"):
    script = ('exec 3<>/dev/tcp/127.0.0.1/%d; printf "%s %s HTTP/1.0\\r\\nHost: x\\r\\nContent-Length: 0\\r\\n\\r\\n" >&3; cat <&3'
              % (port, method, path))
    code, out = _exec(settings.ollama_container, ["bash", "-c", script])
    if code != 0:
        raise RuntimeError("llama-server erisilemedi")
    return logic.http_body(out)


def slots():
    port = llama_port()
    if not port:
        return []
    try:
        return logic.parse_slots(_bash_http(port, "/slots"))
    except Exception:
        _port_cache["ts"] = 0  # model may have been reloaded; find the port again
        raise


def inflight():
    code, out = _exec(settings.ollama_container, ["cat", "/proc/net/tcp", "/proc/net/tcp6"])
    return logic.count_established(out.decode("utf-8", "replace"), 11434)


def ollama_ps():
    r = httpx.get(settings.ollama_url + "/api/ps", timeout=5)
    r.raise_for_status()
    models = r.json().get("models") or []
    out = []
    for m in models:
        size, vram = m.get("size") or 0, m.get("size_vram") or 0
        out.append({"name": m.get("name"), "size_gb": round(size / 1e9, 1), "gpu_pct": round(100 * vram / size) if size else 0,
                    "context": m.get("context_length"), "expires": m.get("expires_at")})
    return out


def ollama_version():
    try:
        return httpx.get(settings.ollama_url + "/api/version", timeout=3).json().get("version")
    except Exception:
        return None


# --- Docker containers ---------------------------------------------------------
def _uptime(started):
    try:  # "2026-11-26T15:01:02.123456789Z" -> down to seconds, UTC
        t = dt.datetime.strptime(started[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None
    return int((dt.datetime.now(dt.timezone.utc) - t).total_seconds())


def services(with_stats=True):
    out = []
    for name in settings.services:
        try:
            c = dk().containers.get(name)
            st = c.attrs.get("State", {})
            item = {"name": name, "status": c.status, "health": (st.get("Health") or {}).get("Status"),
                    "uptime_s": _uptime(st.get("StartedAt", "")) if c.status == "running" else None,
                    "restarts": c.attrs.get("RestartCount", 0), "image": c.attrs.get("Config", {}).get("Image", ""),
                    "version": (c.attrs.get("Config", {}).get("Labels") or {}).get("org.opencontainers.image.version")}
            if with_stats and c.status == "running":
                try:
                    # one_shot: doesn't wait for two CPU samples (per container ~2 s -> ~0.01 s)
                    s = c.stats(stream=False, one_shot=True)
                    ms = s.get("memory_stats") or {}
                    # like docker stats: don't count file cache (inactive_file)
                    mem = (ms.get("usage") or 0) - ((ms.get("stats") or {}).get("inactive_file") or 0)
                    item["mem_mb"] = round(max(0, mem) / 1048576)
                except Exception:
                    item["mem_mb"] = None
            out.append(item)
        except docker.errors.NotFound:
            out.append({"name": name, "status": "missing"})
    return out


def restart_service(name):
    if name not in settings.services:
        raise ValueError("bilinmeyen servis")
    dk().containers.get(name).restart(timeout=30)


def service_logs(name, tail=200):
    if name not in settings.services:
        raise ValueError("bilinmeyen servis")
    raw = dk().containers.get(name).logs(tail=tail, timestamps=True).decode("utf-8", "replace")
    lines = raw.splitlines()
    # filter out noisy GIN HEAD /api/ps lines
    return [ln for ln in lines if "HEAD     \"/\"" not in ln and "\"/api/ps\"" not in ln][-tail:]


def host_stats():
    def read(p):
        with open(p) as f:
            return f.read()
    out = {}
    try:
        mi = {l.split(":")[0]: int(l.split()[1]) for l in read("/proc/meminfo").splitlines()}
        out["ram_total_gb"] = round(mi["MemTotal"] / 1048576)
        out["ram_used_gb"] = round((mi["MemTotal"] - mi["MemAvailable"]) / 1048576)
    except Exception:
        pass
    try:
        la = read("/proc/loadavg").split()
        import os
        out["load1"] = float(la[0])
        out["cpus"] = os.cpu_count()
    except Exception:
        pass
    try:
        import shutil
        du = shutil.disk_usage(settings.compose_dir)
        out["disk_total_gb"] = round(du.total / 1e9)
        out["disk_used_gb"] = round(du.used / 1e9)
    except Exception:
        pass
    return out


# --- Open WebUI ----------------------------------------------------------------
def _wdb():
    c = sqlite3.connect(settings.webui_db, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def webui_users():
    with _wdb() as c:
        rows = c.execute("select id,name,email,role,created_at,last_active_at from user order by created_at desc").fetchall()
    return [dict(r) for r in rows]


def webui_set_role(user_id, role):
    if role not in ("user", "pending"):
        raise ValueError("gecersiz rol")
    with _wdb() as c:
        n = c.execute("update user set role=? where id=? and role!='admin'", (role, user_id)).rowcount
    if not n:
        raise ValueError("kullanici bulunamadi")


def webui_delete_pending(user_id):
    with _wdb() as c:
        r = c.execute("select role from user where id=?", (user_id,)).fetchone()
        if not r or r["role"] != "pending":
            raise ValueError("sadece onay bekleyen kayit silinebilir")
        c.execute("delete from auth where id=?", (user_id,))
        c.execute("delete from user where id=?", (user_id,))
