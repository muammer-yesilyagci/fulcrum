"""Models defined in LiteLLM and live status of (remote) models running outside this server.

Remote model: any model registered in LiteLLM but not running on Ollama (SGLang, vLLM, llama.cpp or another OpenAI-compatible server).
Status is read from the model's /metrics endpoint, or from llama.cpp's /slots when metrics are off (time to first token and cache hit
then come from LiteLLM's request log); otherwise only reachability is shown."""
import os
import threading
import time
from urllib.parse import urlsplit

import httpx

from . import litellm, logic, store
from .config import settings

POLL_S = 5
_cache = {"t": 0, "list": None}
_info = {}     # name -> (time, max concurrent requests)
remote = {}    # name -> last status
_min = {}      # name -> per-minute totals
_hist = {}     # name -> [(ts, counters)] last 10 min
_nometrics = {}  # name -> time: /metrics missing or unreachable; don't ask for 10 min
_noslots = {}   # name -> time: no llama.cpp /slots either
_slots = {}     # name -> {"state", "acc": [decoded, prompt processed]} for llama.cpp /slots
_logstats = {}  # name -> (time, {ttft, hit_pct}) from LiteLLM's log, for llama.cpp
_keys = {"t": 0, "map": {}}  # api_base -> key


def _auth(m):
    """If the remote model needs a key, the same key as LiteLLM: 'os.environ/X' in config.yaml -> X in /srv/ai/.env.
    The key is kept in memory only, never written anywhere or shown."""
    if time.time() - _keys["t"] > 60:
        try:
            envs = logic.key_envs(open(settings.litellm_config).read())
            try:
                envfile = logic.parse_env(open(os.path.join(settings.compose_dir, ".env")).read())
            except OSError:
                envfile = {}
            _keys["map"] = {b: os.environ.get(e) or envfile.get(e) for b, e in envs.items()}
        except OSError:
            pass
        _keys["t"] = time.time()
    k = _keys["map"].get(m["api_base"].rstrip("/"))
    return {"Authorization": "Bearer " + k} if k else {}
_lock = threading.Lock()


def all_models(max_age=60):
    """[{name, ctx, api_base, model, local}] - last known list if LiteLLM is unreachable."""
    if _cache["list"] is not None and time.time() - _cache["t"] < max_age:
        return _cache["list"]
    try:
        out = logic.parse_model_info(litellm.model_info(), settings.public_model)
    except Exception:
        out = _cache["list"] or [{"name": settings.public_model, "ctx": None, "api_base": "", "model": "", "local": True}]
        _cache.update(t=time.time() - max_age + 15, list=out)  # retry after 15 s
        return out
    _cache.update(t=time.time(), list=out)
    return out


def names():
    return [m["name"] for m in all_models()]


def _limit(m, root):
    t, v = _info.get(m["name"], (0, None))
    if time.time() - t < 600:
        return v
    try:
        r = httpx.get(root + "/get_server_info", timeout=5, headers=_auth(m))
        v = int(r.json().get("max_running_requests")) if r.status_code == 200 else None
    except Exception:
        v = None
    _info[m["name"]] = (time.time(), v)
    return v


def poll_one(m):
    now = time.time()
    base = m["api_base"].rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    st = {"name": m["name"], "host": urlsplit(base).hostname or "", "ctx": m["ctx"], "up": False, "metrics": False,
          "running": 0, "queue": 0, "kv": None, "engine": None, "max": None, "error": None, "checked": int(now),
          "tok_s": None, "read_s": None, "ttft": None, "hit_pct": None}
    try:
        g = None
        if now - _nometrics.get(m["name"], 0) > 600:
            r = httpx.get(root + "/metrics", timeout=4, headers=_auth(m))
            g = logic.parse_engine_metrics(r.text) if r.status_code == 200 else None
            if g is None:
                _nometrics[m["name"]] = now
        if g is None and now - _nometrics.get(m["name"], 0) <= 600 and now - _noslots.get(m["name"], 0) > 600:
            g = _from_slots(m, root)
        if g:
            h = _hist.setdefault(m["name"], [])
            c = {k: g.pop(k) for k in logic.COUNTERS}
            if h and any(c[k] is not None and h[-1][1].get(k) is not None and c[k] < h[-1][1][k] for k in c):
                h.clear()  # model restarted, counters reset
            h.append((now, c))
            while h[0][0] < now - 610:
                h.pop(0)
            mx = g.pop("max", None)
            st.update(g, up=True, metrics=True, max=mx or _limit(m, root))
            st.update(logic.engine_rates(h, now))
            if st["engine"] == "llama.cpp":
                st.update(_log_stats(m["name"], now))
        else:
            # Keyless reachability: /health first (needs no key), else /models
            r = httpx.get(root + "/health", timeout=4)
            if r.status_code in (404, 405):
                r = httpx.get(base + "/models", timeout=4, headers=_auth(m))
            st["up"] = r.status_code < 500
            if not st["up"]:
                st["error"] = "HTTP %d" % r.status_code
    except Exception as e:
        st["error"] = type(e).__name__
    prev = remote.get(m["name"])
    st["fails"] = 0 if st["up"] else (prev or {}).get("fails", 0) + 1
    st["since"] = prev["since"] if prev and prev["up"] == st["up"] else int(now)
    return st


def _from_slots(m, root):
    """llama.cpp without --metrics: running/max from /slots, token rates from per-slot counters."""
    r = httpx.get(root + "/slots", timeout=4, headers=_auth(m))
    data = r.json() if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json") else None
    if not isinstance(data, list) or not data or "is_processing" not in data[0]:
        _noslots[m["name"]] = time.time()
        _slots.pop(m["name"], None)
        return None
    s = _slots.setdefault(m["name"], {"state": None, "acc": [0, 0]})
    st, s["state"], (dec, pre) = logic.llama_slots(data, s["state"])
    s["acc"][0] += dec
    s["acc"][1] += pre
    st.update(dec=s["acc"][0], pre=s["acc"][1], hit=None, ttft_s=None, ttft_n=None)
    return st


def _log_stats(name, now):
    """llama.cpp has no time-to-first-token or cache counters: read them from LiteLLM's request log, every 30 s."""
    t, v = _logstats.get(name, (0, None))
    if now - t >= 30:
        try:
            v = logic.log_latency_cache(litellm.latency_cache(name))
        except Exception:
            v = {"ttft": None, "hit_pct": None}
        _logstats[name] = (now, v)
    return v


def _account(st):
    """Per-minute summary: for load and reachability history."""
    m = int(time.time() // 60 * 60)
    a = _min.get(st["name"])
    if a and a["start"] != m:
        n = a["n"] or 1
        store.execute("insert or replace into remote_samples(ts,model,up,busy_avg,busy_max,queue_max,tok_s) values(?,?,?,?,?,?,?)",
                      (a["start"], st["name"], 1 if a["up"] * 2 >= n else 0, a["busy"] / n, a["busy_max"], a["queue_max"], a["tok"] / n))
        a = None
    if not a:
        a = _min[st["name"]] = {"start": m, "n": 0, "up": 0, "busy": 0, "busy_max": 0, "queue_max": 0, "tok": 0}
    a["n"] += 1
    a["up"] += 1 if st["up"] else 0
    a["busy"] += st["running"]
    a["tok"] += st["tok_s"] or 0
    a["busy_max"] = max(a["busy_max"], st["running"])
    a["queue_max"] = max(a["queue_max"], st["queue"])


def poll_all():
    ms = [m for m in all_models() if not m["local"] and m["api_base"]]
    for m in ms:
        st = poll_one(m)
        with _lock:
            remote[m["name"]] = st
        _account(st)
    with _lock:
        for k in [k for k in remote if k not in {m["name"] for m in ms}]:
            del remote[k]


def remote_list():
    with _lock:
        # don't report "down" after a single failed attempt
        out = [dict(v, up=v["up"] or v["fails"] < 2) for v in remote.values()]
    for v in out:
        v["minutes"] = minutes_last_hour(v["name"])
        r = store.query("select count(*) n, sum(up) up, min(ts) t from remote_samples where model=? and ts >= ?",
                        (v["name"], int(time.time()) - 86400))[0]
        v["uptime_24h"] = round(100 * (r["up"] or 0) / r["n"], 1) if r["n"] else None
        v["watched_h"] = round((time.time() - r["t"]) / 3600, 1) if r["t"] else 0
    return out


def minutes_last_hour(name):
    """Same row layout as jobs.minutes_last_hour: [ts, busy_avg, busy_max, queue_max, up, -, tok_s]."""
    now_m = int(time.time()) // 60 * 60
    rows = store.query("""select ts, busy_avg, busy_max, queue_max, up, tok_s from remote_samples
                          where model = ? and ts >= ? and ts < ? order by ts""", (name, now_m - 59 * 60, now_m))
    out = [[r["ts"], round(r["busy_avg"] or 0, 2), r["busy_max"] or 0, r["queue_max"] or 0, r["up"], None, round(r["tok_s"] or 0, 1)] for r in rows]
    a = dict(_min.get(name) or {})
    if a.get("start") == now_m and a["n"]:
        n = a["n"]
        out.append([now_m, round(a["busy"] / n, 2), a["busy_max"], a["queue_max"], 1 if a["up"] * 2 >= n else 0, None, round(a["tok"] / n, 1)])
    return out


def _loop():
    while True:
        t0 = time.time()
        try:
            poll_all()
        except Exception:
            pass
        time.sleep(max(1, POLL_S - (time.time() - t0)))


def start():
    threading.Thread(target=_loop, daemon=True, name="remote-models").start()


def chat(name, prompt, think, max_tokens):
    """Playground: direct question to a remote model."""
    m = next((x for x in all_models() if x["name"] == name and not x["local"] and x["api_base"]), None)
    if not m:
        raise RuntimeError("model bulunamadı")
    body = {"model": m["model"].split("/", 1)[-1], "stream": False, "max_tokens": max(64, min(int(max_tokens), 16384)),
            "messages": [{"role": "user", "content": prompt[:20000]}]}
    if think == "none":
        body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        body["reasoning_effort"] = think
    t0 = time.time()
    r = httpx.post(m["api_base"].rstrip("/") + "/chat/completions", json=body, timeout=600, headers=_auth(m))
    r.raise_for_status()
    d = r.json()
    total = time.time() - t0
    msg = d["choices"][0]["message"]
    n = (d.get("usage") or {}).get("completion_tokens") or 0
    return {"content": (msg.get("content") or "").strip(), "thinking": msg.get("reasoning_content") or "", "eval_count": n,
            "tps": round(n / total, 1) if n and total else None, "first_s": None, "total_s": round(total, 1),
            "done_reason": d["choices"][0].get("finish_reason")}
