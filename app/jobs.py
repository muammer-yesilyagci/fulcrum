"""Background jobs: live sampler, applying context/slot settings, speed test, playground."""
import concurrent.futures as cf
import shutil
import subprocess
import threading
import time

import httpx

from . import logic, models, sources, store
from .config import settings

# --- live status ----------------------------------------------------------------
live = {"ts": 0, "gpu": {}, "slots": [], "inflight": 0, "queue": 0, "busy": 0, "tok_s": 0.0,
        "alerts": [], "ollama_ok": False, "error": None}
history = []  # last 1 hour: (ts, busy, queue, tok_s)
tracker = logic.StuckTracker(settings.stuck_minutes, settings.stuck_tokens)
_minute = {"start": 0, "n": 0, "busy": 0, "busy_max": 0, "queue_max": 0, "util": 0, "mem": 0, "temp": 0, "power": 0,
           "tok": 0, "up": 0}
_prev_decoded = {}
_paused = threading.Event()  # sampling pauses while the model reloads


def _sample_once():
    now = time.time()
    g = sources.gpu()
    try:
        sl = sources.slots()
        inf = sources.inflight()
        ok = True
        err = None
    except Exception as e:
        sl, inf, ok, err = [], 0, False, str(e)[:200]
    # generated token rate: increase of n_decoded in slots
    dt_s = max(0.5, now - (live["ts"] or now - 2))
    produced = 0
    for s in sl:
        key = (s["id"], s["task"])
        prev = _prev_decoded.get(key, 0)
        if s["decoded"] >= prev:
            produced += s["decoded"] - prev
        _prev_decoded[key] = s["decoded"]
    if len(_prev_decoded) > 200:
        live_keys = {(s["id"], s["task"]) for s in sl}
        for k in list(_prev_decoded):
            if k not in live_keys:
                del _prev_decoded[k]
    tok_s = produced / dt_s if live["ts"] else 0.0
    alerts = tracker.update(sl, now)
    busy = sum(1 for s in sl if s["busy"])
    queue = logic.queue_length(inf, busy, len(sl))
    live.update(ts=now, gpu=g, slots=sl, inflight=inf, queue=queue, busy=busy, tok_s=round(tok_s, 1), alerts=alerts,
                ollama_ok=ok, error=err)
    history.append((int(now), busy, queue, round(tok_s, 1)))
    cutoff = now - 3600
    while history and history[0][0] < cutoff:
        history.pop(0)
    # per-minute summary
    m = int(now // 60 * 60)
    if _minute["start"] and m != _minute["start"]:
        _flush_minute()
    if _minute["start"] != m:
        _minute.update(start=m, n=0, busy=0, busy_max=0, queue_max=0, util=0, mem=0, temp=0, power=0, tok=0, up=0)
    _minute["n"] += 1
    _minute["busy"] += busy
    _minute["busy_max"] = max(_minute["busy_max"], busy)
    _minute["queue_max"] = max(_minute["queue_max"], queue)
    _minute["util"] += g.get("util") or 0
    _minute["mem"] += g.get("mem_used_gb") or 0
    _minute["temp"] = max(_minute["temp"], g.get("temp") or 0)
    _minute["power"] += g.get("power") or 0
    _minute["tok"] += tok_s
    _minute["up"] += 1 if ok else 0


def _flush_minute():
    n = _minute["n"] or 1
    store.execute("""insert or replace into samples(ts,busy_avg,busy_max,queue_max,gpu_util,gpu_mem,gpu_temp,gpu_power,tok_s,ollama_up)
                     values(?,?,?,?,?,?,?,?,?,?)""",
                  (_minute["start"], _minute["busy"] / n, _minute["busy_max"], _minute["queue_max"], _minute["util"] / n,
                   _minute["mem"] / n, _minute["temp"], _minute["power"] / n, _minute["tok"] / n,
                   1 if _minute["up"] * 2 >= n else 0))


def sampler_loop(interval=2.0):
    last_prune = 0
    while True:
        t0 = time.time()
        if not _paused.is_set():
            try:
                _sample_once()
            except Exception as e:
                live["error"] = str(e)[:200]
        if t0 - last_prune > 86400:
            store.prune()
            last_prune = t0
        time.sleep(max(0.2, interval - (time.time() - t0)))


def minutes_last_hour():
    """Per-minute summaries of the last 60 minutes for the chart (from the persistent table; survives panel restarts)
    + live summary of the current minute. Row: [ts, busy_avg, busy_max, queue_max, ollama_up, gpu_util, tok_s]."""
    now_m = int(time.time()) // 60 * 60
    rows = store.query("""select ts, busy_avg, busy_max, queue_max, ollama_up, gpu_util, tok_s from samples
                          where ts >= ? and ts < ? order by ts""", (now_m - 59 * 60, now_m))
    out = [[r["ts"], round(r["busy_avg"] or 0, 2), r["busy_max"] or 0, r["queue_max"] or 0, r["ollama_up"],
            round(r["gpu_util"] or 0), round(r["tok_s"] or 0, 1)] for r in rows]
    m = dict(_minute)
    if m["start"] == now_m and m["n"]:
        n = m["n"]
        out.append([now_m, round(m["busy"] / n, 2), m["busy_max"], m["queue_max"], 1 if m["up"] * 2 >= n else 0,
                    round(m["util"] / n), round(m["tok"] / n, 1)])
    return out


def start_sampler():
    threading.Thread(target=sampler_loop, daemon=True, name="sampler").start()


def autoload_once(al):
    """Loads the model if it is not in memory. Needed because Ollama only loads the model on the first request."""
    try:
        names = [m["name"] for m in sources.ollama_ps()]
    except Exception:
        return None  # Ollama not up yet; check again next round
    if not al.should_load(names, settings.ollama_model, _paused.is_set() or job["state"] == "running", time.time()):
        return None
    t0 = time.time()
    try:
        httpx.post(settings.ollama_url + "/api/generate", timeout=600,
                   json={"model": settings.ollama_model, "keep_alive": -1}).raise_for_status()
        ok, note = True, "%d sn" % (time.time() - t0)
    except Exception as e:
        ok, note = False, str(e)[:200]
    al.done(ok, time.time())
    store.audit("panel", "autoload", ("yüklendi, " if ok else "hata: ") + note)
    return ok


def autoload_loop(interval=10.0):
    al = logic.AutoLoader()
    while True:
        try:
            autoload_once(al)
        except Exception as e:
            print("autoload:", str(e)[:200], flush=True)
        time.sleep(interval)


def start_autoload():
    if settings.autoload:
        threading.Thread(target=autoload_loop, daemon=True, name="autoload").start()


# --- one-off jobs (one at a time) -------------------------------------------------
job = {"kind": None, "state": "idle", "step": "", "result": None, "error": None, "started": 0, "log": []}
_job_lock = threading.Lock()


def _start(kind, fn, *args):
    with _job_lock:
        if job["state"] == "running":
            raise RuntimeError("Başka bir işlem sürüyor: " + str(job["kind"]))
        job.update(kind=kind, state="running", step="Başlıyor", result=None, error=None, started=time.time(), log=[])

    def run():
        try:
            job["result"] = fn(*args)
            job["state"] = "done"
        except Exception as e:
            job["error"] = str(e)[:400]
            job["state"] = "error"
        finally:
            _paused.clear()
    threading.Thread(target=run, daemon=True, name=kind).start()


def _step(msg):
    job["step"] = msg
    job["log"].append([int(time.time()), msg])


# --- context / slot settings -------------------------------------------------------
def current_config():
    text = open(settings.compose_file).read()
    return {"slots": int(logic.get_compose_env(text, "OLLAMA_NUM_PARALLEL") or 0),
            "ctx": int(logic.get_compose_env(text, "OLLAMA_CONTEXT_LENGTH") or 0)}


def _compose(*args, timeout=300):
    r = subprocess.run(["docker", "compose", "-f", settings.compose_file, *args], cwd=settings.compose_dir,
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError("docker compose: " + (r.stderr or r.stdout)[-300:])
    return r.stdout


def _write_compose(slots, ctx):
    text = open(settings.compose_file).read()
    text = logic.set_compose_env(text, "OLLAMA_NUM_PARALLEL", slots)
    text = logic.set_compose_env(text, "OLLAMA_CONTEXT_LENGTH", ctx)
    with open(settings.compose_file, "w") as f:
        f.write(text)


def _load_and_check(ctx):
    """Recreates Ollama, loads the model, returns the GPU placement."""
    _compose("up", "-d", "ollama")
    for _ in range(60):
        try:
            httpx.get(settings.ollama_url + "/api/version", timeout=3).raise_for_status()
            break
        except Exception:
            time.sleep(2)
    _step("Model yükleniyor (1–2 dk)")
    r = httpx.post(settings.ollama_url + "/api/generate", timeout=600,
                   json={"model": settings.ollama_model, "prompt": "merhaba", "stream": False, "think": False,
                         "options": {"num_predict": 2}})
    r.raise_for_status()
    ps = [m for m in sources.ollama_ps() if m["name"].split(":")[0] == settings.ollama_model.split(":")[0]]
    if not ps:
        raise RuntimeError("model yüklenmedi")
    return ps[0]


def _apply(slots, ctx, user):
    old = current_config()
    est = logic.estimate_vram(slots, ctx, settings.gpu_mem_total_gb)
    backup = settings.compose_file + ".panel-bak"
    shutil.copy(settings.compose_file, backup)
    _paused.set()
    _step("Ayar yazılıyor: %d × %d" % (slots, ctx))
    _write_compose(slots, ctx)
    result, note = "applied", ""
    try:
        _step("Ollama yeniden başlatılıyor")
        ps = _load_and_check(ctx)
        if ps["gpu_pct"] < 100 or (ps.get("context") and int(ps["context"]) != ctx):
            result, note = "rolled_back", "%%%d işlemciye taştı" % (100 - ps["gpu_pct"])
    except Exception as e:
        result, note = "rolled_back", "hata: " + str(e)[:150]
    if result == "rolled_back":
        _step("Sığmadı, eski ayara dönülüyor (%d × %d)" % (old["slots"], old["ctx"]))
        shutil.copy(backup, settings.compose_file)
        try:
            _load_and_check(old["ctx"])
        except Exception as e:
            note += " · eski ayar yüklenirken hata: " + str(e)[:100]
    else:
        g = sources.gpu()
        note = "%%100 GPU · %.1f GB" % (g.get("mem_used_gb") or 0)
        _step("LiteLLM bağlam sınırı güncelleniyor")
        try:
            text = open(settings.litellm_config).read()
            with open(settings.litellm_config, "w") as f:
                f.write(logic.set_litellm_max_input(text, settings.public_model, ctx))
            sources.restart_service("litellm")
        except Exception as e:
            note += " · LiteLLM güncellenemedi: " + str(e)[:100]
    g = sources.gpu()
    store.execute("insert into config_history(ts,slots,ctx,result,note,used_gb) values(?,?,?,?,?,?)",
                  (int(time.time()), slots, ctx, result, note, g.get("mem_used_gb")))
    store.audit(user, "config", "%d x %d -> %s (%s)" % (slots, ctx, result, note))
    _step("Bitti")
    return {"result": result, "note": note, "estimate": est}


def apply_config(slots, ctx, user):
    if not (1 <= slots <= 32) or not (4096 <= ctx <= 1048576):
        raise ValueError("geçersiz değer")
    _start("config", _apply, slots, ctx, user)


# --- speed test ---------------------------------------------------------------------
def _gen(prompt, num_predict, think=False, timeout=900):
    r = httpx.post(settings.ollama_url + "/api/generate", timeout=timeout,
                   json={"model": settings.ollama_model, "prompt": prompt, "stream": False, "think": think,
                         "options": {"num_predict": num_predict}})
    r.raise_for_status()
    d = r.json()
    ev = d.get("eval_count") or 0
    evd = (d.get("eval_duration") or 1) / 1e9
    pc = d.get("prompt_eval_count") or 0
    pcd = (d.get("prompt_eval_duration") or 1) / 1e9
    return {"gen_tps": round(ev / evd, 1) if ev else None, "prompt_tokens": pc,
            "prefill_tps": round(pc / pcd) if pc else None, "total_s": round((d.get("total_duration") or 0) / 1e9, 1)}


def _filler(n_lines):
    return "\n".join("Kayıt %d: sunucu normal, disk yüzde %d, sıcaklık %d." % (i, i % 97, 40 + i % 30) for i in range(n_lines)) + \
        "\n\nYukarıdaki kayıtların sayısını tek cümleyle söyle."


_bench_mine = [0]  # number of the test's own requests running right now


def _gen_counted(*a, **k):
    _bench_mine[0] += 1
    try:
        return _gen(*a, **k)
    finally:
        _bench_mine[0] -= 1


def _bench(parallel, user):
    cfg = current_config()
    out = {"cfg": "%d × %dK" % (cfg["slots"], cfg["ctx"] // 1024)}
    # Are other users' requests running during the test? (live busy slots - test's own requests; must be seen 3 s in a row)
    others = {"max": 0, "streak": 0, "run": True}

    def watch():
        while others["run"]:
            o = max(0, (live.get("busy") or 0) - _bench_mine[0])
            others["streak"] = others["streak"] + 1 if o else 0
            if others["streak"] >= 3:
                others["max"] = max(others["max"], o)
            time.sleep(1)
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    try:
        _step("Kısa cevap hızı ölçülüyor")
        out["short"] = _gen_counted("Yapay zekanın yazılım geliştirmedeki üç faydasını kısaca anlat.", 300)
        _step("20K token girdi okunuyor")
        out["p20"] = _gen_counted(_filler(700), 20)
        _step("60K token girdi okunuyor")
        out["p60"] = _gen_counted(_filler(2100), 20)
        if parallel:
            n = cfg["slots"] or 6
            _step("%d eşzamanlı istek" % n)
            with cf.ThreadPoolExecutor(n) as ex:
                res = list(ex.map(lambda i: _gen_counted("Docker ile Kubernetes farkını 200 kelimeyle anlat. (%d)" % i, 400), range(n)))
            vals = [r["gen_tps"] for r in res if r["gen_tps"]]
            out["parallel"] = {"n": n, "per_req_tps": round(sum(vals) / len(vals), 1) if vals else None}
    finally:
        others["run"] = False
    out["others_busy"] = others["max"]
    store.execute("insert into bench(ts,cfg,data) values(?,?,?)", (int(time.time()), out["cfg"], __import__("json").dumps(out)))
    store.audit(user, "bench", out["cfg"])
    _step("Bitti")
    return out


def start_bench(parallel, user):
    _start("bench", _bench, parallel, user)


# --- playground -----------------------------------------------------------------
def playground(prompt, think, max_tokens, model=None):
    if model and model != settings.public_model:
        return models.chat(model, prompt, think if think in ("none", "low", "medium", "high") else "low", max_tokens)
    if think not in ("none", "low", "medium", "high"):
        think = "low"
    t0 = time.time()
    r = httpx.post(settings.ollama_url + "/api/chat", timeout=600, json={
        "model": settings.ollama_model, "stream": False, "think": False if think == "none" else think,
        "messages": [{"role": "user", "content": prompt[:20000]}], "options": {"num_predict": max(64, min(int(max_tokens), 16384))}})
    r.raise_for_status()
    d = r.json()
    msg = d.get("message") or {}
    ev = d.get("eval_count") or 0
    evd = (d.get("eval_duration") or 1) / 1e9
    first = ((d.get("load_duration") or 0) + (d.get("prompt_eval_duration") or 0)) / 1e9
    return {"content": msg.get("content") or "", "thinking": msg.get("thinking") or "", "eval_count": ev,
            "tps": round(ev / evd, 1) if ev else None, "first_s": round(first, 2), "total_s": round(time.time() - t0, 1),
            "done_reason": d.get("done_reason")}
