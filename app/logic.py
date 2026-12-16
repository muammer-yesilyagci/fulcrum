"""Pure (side-effect-free) calculation and parsing functions. Tests call these directly."""
import json
import os
import re

# --- GPU memory estimate -----------------------------------------------------
# 2026-11-26 measurements (inkling-2-mini IQ4_NL, q8_0 KV, num_batch 128, RTX A6000):
#   model weights 16.33 GB + vision projector ~0.1 GB
#   global (8 layers) KV: ~0.0166 MB / token / slot
#   short window (SWA, 40 layers, 1024 tokens): ~106 MB / slot
#   compute buffer: per-slot context x ~0.0304 MB (ubatch 128)
#   other (CUDA context, recurrent state etc.): ~1.0 GB
# Units are GiB (llama.cpp and nvidia-smi MiB / 1024). 6 x 212992: measured 45819 MiB = 44.7 GiB, estimate 44.8 GiB.
# Defaults are the measurement above; for another model / GPU, calibrate with the VRAM_* environment variables.
MODEL_GB = float(os.environ.get("VRAM_MODEL_GB", "16.1"))   # 16330 MiB weights + 99 MiB projector
OTHER_GB = float(os.environ.get("VRAM_OTHER_GB", "1.0"))
KV_MB_PER_TOKEN = float(os.environ.get("VRAM_KV_MB_PER_TOKEN", "0.0166"))
SWA_GB_PER_SLOT = float(os.environ.get("VRAM_SWA_GB_PER_SLOT", "0.106"))
COMPUTE_MB_PER_CTX = float(os.environ.get("VRAM_COMPUTE_MB_PER_CTX", "0.0304"))
SAFE_MARGIN_GB = float(os.environ.get("VRAM_SAFE_MARGIN_GB", "1.5"))


def estimate_vram(slots, ctx, total_gb=48.0):
    kv = slots * ctx * KV_MB_PER_TOKEN / 1024
    swa = slots * SWA_GB_PER_SLOT
    comp = ctx * COMPUTE_MB_PER_CTX / 1024
    used = MODEL_GB + kv + swa + comp + OTHER_GB
    free = total_gb - used
    if free >= SAFE_MARGIN_GB:
        verdict = "fits"
    elif free >= 0:
        verdict = "tight"
    else:
        verdict = "no"
    return {
        "slots": slots, "ctx": ctx, "total_tokens": slots * ctx,
        "model_gb": round(MODEL_GB, 2), "kv_gb": round(kv, 2), "swa_gb": round(swa, 2),
        "compute_gb": round(comp, 2), "other_gb": OTHER_GB,
        "used_gb": round(used, 2), "free_gb": round(free, 2), "total_gb": total_gb, "verdict": verdict,
    }


# --- docker-compose / litellm config editing -----------------------------------
def set_compose_env(text, key, value):
    """Changes the value on the `- KEY=value` line (keeps the comment). ValueError if not found."""
    pat = re.compile(r"^(\s*-\s*" + re.escape(key) + r"=)([^\s#]*)", re.M)
    if not pat.search(text):
        raise ValueError(key + " bulunamadi")
    return pat.sub(lambda m: m.group(1) + str(value), text, count=1)


def get_compose_env(text, key):
    m = re.search(r"^\s*-\s*" + re.escape(key) + r"=([^\s#]*)", text, re.M)
    return m.group(1) if m else None


def set_litellm_max_input(text, model_name, value):
    """Changes max_input_tokens in the given model's block in config.yaml."""
    lines = text.split("\n")
    in_block = False
    done = False
    for i, line in enumerate(lines):
        m = re.match(r"\s*-\s*model_name:\s*(\S+)", line)
        if m:
            in_block = m.group(1) == model_name
            continue
        if in_block and re.match(r"\s*max_input_tokens:\s*\d+", line):
            lines[i] = re.sub(r"(max_input_tokens:\s*)\d+", r"\g<1>" + str(value), line)
            done = True
            in_block = False
    if not done:
        raise ValueError("max_input_tokens bulunamadi: " + model_name)
    return "\n".join(lines)


# --- llama-server /slots ---------------------------------------------------------
def http_body(raw):
    """Extracts the body from a raw HTTP/1.0 response."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    i = raw.find("\r\n\r\n")
    return raw[i + 4:] if i >= 0 else raw


def parse_slots(body):
    data = json.loads(body)
    out = []
    for s in data:
        nt = (s.get("next_token") or [{}])[0] or {}
        n_prompt = int(s.get("n_prompt_tokens") or 0)
        processed = int(s.get("n_prompt_tokens_processed") or 0)
        cached = int(s.get("n_prompt_tokens_cache") or 0)
        decoded = int(nt.get("n_decoded") or 0)
        busy = bool(s.get("is_processing"))
        if not busy:
            phase = "idle"
        elif decoded > 0:
            phase = "generating"
        else:
            phase = "reading"
        read_pct = 0
        if n_prompt:
            read_pct = min(100, round(100 * (processed + cached) / n_prompt))
        out.append({
            "id": s.get("id"), "task": s.get("id_task"), "n_ctx": int(s.get("n_ctx") or 0),
            "busy": busy, "phase": phase, "n_prompt": n_prompt, "read_pct": read_pct,
            "decoded": decoded, "max_tokens": int((s.get("params") or {}).get("n_predict") or 0),
        })
    return out


def port_from_args(args):
    m = re.search(r"--port\s+(\d+)", args or "")
    return int(m.group(1)) if m else None


def count_established(proc_net_tcp_text, port):
    """Number of ESTABLISHED connections with local port `port` in /proc/net/tcp{,6} text."""
    hexport = "%04X" % port
    n = 0
    for line in proc_net_tcp_text.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0] == "sl":
            continue
        local, state = parts[1], parts[3]
        if state == "01" and local.upper().endswith(":" + hexport):
            n += 1
    return n


def queue_length(inflight, busy, n_slots):
    """Requests waiting in the queue. A request arriving while a slot is free is served at once, so a real queue
    only forms when all slots are busy. Since LiteLLM keeps the connection open after a request ends (keep-alive),
    'open connections - busy slots' would show a fake queue while a slot is free."""
    if not n_slots or busy < n_slots:
        return 0
    return max(0, inflight - busy)


class AutoLoader:
    """Decides whether to load the model when it is not in memory. Load if missing on 2 checks in a row; on failure
    the wait doubles from 1 min up to 10 min. busy: settings apply / speed test running, stay out."""
    def __init__(self, misses=2, base=60, cap=600):
        self.need, self.base, self.cap = misses, base, cap
        self.misses, self.fails, self.next_try = 0, 0, 0

    def should_load(self, loaded_names, model, busy, now):
        want = model.split(":")[0]
        if busy or any((n or "").split(":")[0] == want for n in loaded_names):
            self.misses = 0
            return False
        self.misses += 1
        return self.misses >= self.need and now >= self.next_try

    def done(self, ok, now):
        self.misses = 0
        self.fails = 0 if ok else self.fails + 1
        self.next_try = 0 if ok else now + min(self.cap, self.base * 2 ** (self.fails - 1))


# --- client classification --------------------------------------------------------
TOOLS = [
    ("claude-cli", "Claude Code", "code"),
    ("claude-code", "Claude Code", "code"),
    ("codex", "Codex", "code"),
    ("qwen-code", "Qwen Code", "code"),
    ("opencode", "OpenCode", "code"),
    ("continue", "Continue", "code"),
    ("cline", "Cline", "code"),
    ("roo", "Roo Code", "code"),
    ("vscode", "VS Code", "code"),
    ("n8n", "n8n", "auto"),
    ("python", "Python", "auto"),
    ("aiohttp", "Python", "auto"),
    ("node", "Node.js", "auto"),
    ("curl", "curl", "auto"),
    ("mozilla", "Tarayıcı", "other"),
]
CATEGORY_LABELS = {"code": "Kodlama araçları", "web": "Web sohbet", "auto": "Otomasyon ve betikler", "other": "Diğer"}


def classify_tool(user_agent, key_alias, web_key_alias="open-webui"):
    if key_alias and key_alias == web_key_alias:
        return "Web sohbet", "web"
    ua = (user_agent or "").lower()
    for needle, label, cat in TOOLS:
        if needle in ua:
            return label, cat
    return "Diğer", "other"


def is_limit_error(message):
    m = (message or "").lower()
    return any(w in m for w in ("rate limit", "ratelimit", "parallel request", "budget", "429", "tpm", "rpm limit"))


ERROR_REASONS = [
    # (phrases searched in the message, description) - first match wins
    (("no api key passed",), "Anahtar gönderilmemiş"),
    (("expected to start with 'sk-'",), "Yanlış anahtar: sk- ile başlamıyor"),
    (("invalid api key", "unable to find token"), "Anahtar bulunamadı (yanlış veya silinmiş)"),
    (("key is blocked",), "Anahtar engelli"),
    (("expired key", "key expired"), "Anahtarın süresi dolmuş"),
    (("budget has been exceeded", "exceeded budget"), "Aylık token kotası doldu"),
    (("limit type: max_parallel",), "Aynı anda istek sınırı"),
    (("rate limit", "ratelimit"), "Dakikada istek sınırı"),
    (("not available for this api key", "not allowed to access model"), "Model bu anahtara açık değil"),
    (("contextwindow", "context size", "context length", "prompt is longer"), "Girdi çok uzun (bağlam sınırı)"),
    (("timeout", "timed out"), "Zaman aşımı"),
    (("connection error", "connection refused", "cannot connect", "service unavailable"), "Modele ulaşılamadı"),
]


def error_reason(message):
    m = (message or "").lower()
    return next((txt for keys, txt in ERROR_REASONS if any(k in m for k in keys)), "")


def key_is_user_id(message, user_ids):
    """If a user ID was entered instead of a key, that user. LiteLLM logs only the first and last 4 characters of the entered value."""
    m = re.search(r"Received=([0-9a-f]{4})\*{4}([0-9a-f]{4}),", message or "")
    hits = [u for u in user_ids if m and len(u) == 36 and u.startswith(m[1]) and u.endswith(m[2])]
    return hits[0] if len(hits) == 1 else None


def parse_budget(v):
    """Monthly token quota (millions). None / empty / "unlimited" = unlimited; otherwise 0 < v <= 10000."""
    if v is None or v == "" or v == "unlimited":
        return None
    b = float(v)
    if not 0 < b <= 10000:
        raise ValueError("Değer aralık dışında")
    return b


def is_real_person(person, user_ids):
    """Whether it counts as a person: a web chat user with a known e-mail or a user still registered in LiteLLM.
    Master key, ownerless keys (alias:), deleted users, anonymous web and keyless requests are not counted."""
    if not person or person == "anon" or person == "default_user_id" or person.startswith("alias:"):
        return False
    if person.startswith("web:"):
        return bool(person[4:])
    return person in user_ids


# --- stuck request detection --------------------------------------------------
class StuckTracker:
    """Tracks how long the task being processed in each slot has been running."""

    def __init__(self, minutes=10, tokens=16000):
        self.minutes = minutes
        self.tokens = tokens
        self.started = {}      # slot id -> (task, first seen time)
        self.dismissed = set()  # (slot, task)

    def update(self, slots, now):
        alerts = []
        for s in slots:
            sid = s["id"]
            if not s["busy"]:
                self.started.pop(sid, None)
                continue
            prev = self.started.get(sid)
            if not prev or prev[0] != s["task"]:
                self.started[sid] = (s["task"], now)
                prev = self.started[sid]
            age = now - prev[1]
            s["age_s"] = int(age)
            reasons = []
            if age >= self.minutes * 60:
                reasons.append("long")
            if s["decoded"] >= self.tokens:
                reasons.append("tokens")
            s["stuck"] = bool(reasons) and (sid, s["task"]) not in self.dismissed
            if s["stuck"]:
                alerts.append({"slot": sid, "task": s["task"], "age_s": int(age), "decoded": s["decoded"],
                               "n_prompt": s["n_prompt"], "reasons": reasons, "started": prev[1]})
        return alerts

    def dismiss(self, slot, task):
        self.dismissed.add((slot, task))
        if len(self.dismissed) > 500:
            self.dismissed = set(list(self.dismissed)[-200:])


# --- password -------------------------------------------------------------------
def hash_password(password, salt=None):
    import hashlib
    import os
    salt = salt or os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    # ":" separator: in a docker compose .env file "$" is taken as a variable
    return "scrypt:" + salt.hex() + ":" + h.hex()


def verify_password(password, stored):
    import hashlib
    import hmac
    try:
        algo, salt_hex, h_hex = stored.replace("$", ":").split(":")
        if algo != "scrypt":
            return False
        h = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except Exception:
        return False


def fmt_tokens(n):
    n = float(n or 0)
    if n >= 1e6:
        return ("%.1fM" % (n / 1e6)).replace(".0M", "M")
    if n >= 1e3:
        return ("%.1fK" % (n / 1e3)).replace(".0K", "K")
    return str(int(n))


def parse_openrouter_price(models_json, model_id):
    """Extracts the model's per-1M-token prices ($) from the OpenRouter /api/v1/models response; None if missing."""
    for m in (models_json or {}).get("data") or []:
        if m.get("id") == model_id:
            p = m.get("pricing") or {}
            try:
                return {"in": round(float(p.get("prompt") or 0) * 1e6, 4), "out": round(float(p.get("completion") or 0) * 1e6, 4),
                        "model": model_id, "name": m.get("name") or model_id}
            except (TypeError, ValueError):
                return None
    return None


# --- multiple models ----------------------------------------------------------------
def parse_model_info(data, local_name):
    """LiteLLM /model/info -> [{name, ctx, api_base, model, local}] ; local model first, each name once."""
    out = {}
    for m in (data or {}).get("data") or []:
        n = m.get("model_name")
        if not n or n in out:
            continue
        p = m.get("litellm_params") or {}
        out[n] = {"name": n, "ctx": (m.get("model_info") or {}).get("max_input_tokens"), "api_base": p.get("api_base") or "",
                  "model": p.get("model") or "", "local": n == local_name}
    return sorted(out.values(), key=lambda x: not x["local"])


def parse_engine_metrics(text):
    """SGLang / vLLM / NInfer Prometheus metrics; None if not recognized.
    running, queue: instantaneous. kv: memory usage (0-1). Others are increasing counters (rate = difference between two reads):
    dec: generated, pre: computed input, hit: input tokens read from cache, ttft_s / ttft_n: time to first token sum / count."""
    def val(name, label=""):
        tot = None
        for line in (text or "").split("\n"):
            if line.startswith(name) and line[len(name):len(name) + 1] in ("{", " ") and label in line:
                try:
                    tot = (tot or 0) + float(line.rsplit(" ", 1)[1])
                except ValueError:
                    pass
        return tot
    r = val("ninfer_requests_running")
    if r is not None:
        used, cap = val("ninfer_device_kv_used_pages"), val("ninfer_device_kv_capacity_pages")
        mx = val("ninfer_max_concurrency")
        out = {"engine": "NInfer", "queue": (val("ninfer_requests_waiting") or 0) + (val("ninfer_requests_paused") or 0),
               "kv": used / cap if used is not None and cap else None, "max": int(mx) if mx else None,
               "dec": val("ninfer_generation_tokens_total"), "pre": val("ninfer_prefill_tokens_total"),
               "hit": val("ninfer_prompt_tokens_cached_total"),
               "ttft_s": val("ninfer_time_to_first_token_seconds_sum"), "ttft_n": val("ninfer_time_to_first_token_seconds_count")}
        out.update(running=int(r), queue=int(out["queue"]))
        return out
    r = val("sglang:num_running_reqs")
    if r is not None:
        n = "sglang:realtime_tokens_total"
        out = {"engine": "SGLang", "queue": val("sglang:num_queue_reqs"), "kv": val("sglang:full_token_usage"),
               "dec": val(n, 'mode="decode"'), "pre": val(n, 'mode="prefill_compute"'), "hit": val(n, 'mode="prefill_cache"'),
               "ttft_s": val("sglang:time_to_first_token_seconds_sum"), "ttft_n": val("sglang:time_to_first_token_seconds_count")}
    else:
        r = val("vllm:num_requests_running")
        if r is None:
            return None
        kv = val("vllm:kv_cache_usage_perc")
        out = {"engine": "vLLM", "queue": val("vllm:num_requests_waiting"), "kv": kv if kv is not None else val("vllm:gpu_cache_usage_perc"),
               "dec": val("vllm:generation_tokens_total"), "pre": val("vllm:prompt_tokens_total"), "hit": None,
               "ttft_s": val("vllm:time_to_first_token_seconds_sum"), "ttft_n": val("vllm:time_to_first_token_seconds_count")}
    out.update(running=int(r), queue=int(out["queue"] or 0))
    return out


def llama_slots(slots, prev):
    """llama.cpp server /slots (used when /metrics is not enabled).
    slots: the JSON list. prev: {slot id: (task id, decoded, prompt processed)} from the previous read, or None on the first read.
    Returns (status, state, (decoded, prompt processed) since prev). Per-slot counters restart with every request,
    so a slot whose task changed counts from zero; on the first read nothing is counted.
    kv: tokens held by running requests (prompt + generated) over n_ctx. Slots share one cache (llama.cpp's unified KV,
    each slot reports the whole n_ctx); idle slots report no tokens, so prompts kept for reuse are not counted."""
    state, dec, pre, running, used, n_ctx = {}, 0, 0, 0, 0, 0
    for s in slots or []:
        nt = (s.get("next_token") or [{}])[0] if isinstance(s.get("next_token"), list) else (s.get("next_token") or {})
        cur = (s.get("id_task"), int(nt.get("n_decoded") or 0), int(s.get("n_prompt_tokens_processed") or 0))
        state[s.get("id")] = cur
        n_ctx = max(n_ctx, int(s.get("n_ctx") or 0))
        if s.get("is_processing"):
            running += 1
            used += int(s.get("n_prompt_tokens") or 0) + cur[1]
        if prev is None:
            continue
        p = prev.get(s.get("id"))
        same = p is not None and p[0] == cur[0]
        dec += max(0, cur[1] - (p[1] if same else 0))
        pre += max(0, cur[2] - (p[2] if same else 0))
    st = {"engine": "llama.cpp", "running": running, "queue": 0, "kv": min(1.0, used / n_ctx) if n_ctx else None,
          "max": len(slots or []) or None}
    return st, state, (dec, pre)


def key_envs(config_text):
    """{api_base: environment variable} from LiteLLM config.yaml text - models using 'api_key: os.environ/X'.
    Read line by line to avoid needing a YAML library; each '- model_name:' starts a new model."""
    out, base, env = {}, None, None

    def flush():
        if base and env:
            out[base.rstrip("/")] = env
    for line in (config_text or "").split("\n"):
        s = line.split("#", 1)[0].strip()
        if s.startswith("- model_name:"):
            flush()
            base = env = None
        elif s.startswith("api_base:"):
            base = s.split(":", 1)[1].strip().strip("'\"")
        elif s.startswith("api_key:") and "os.environ/" in s:
            env = s.split("os.environ/", 1)[1].strip().strip("'\"")
    flush()
    return out


def parse_env(text):
    """docker compose .env text -> dict (comments and blank lines are skipped)."""
    out = {}
    for line in (text or "").split("\n"):
        k, eq, v = line.strip().partition("=")
        if eq and k and not k.startswith("#"):
            out[k.strip()] = v.strip().strip("'\"")
    return out


COUNTERS = ("dec", "pre", "hit", "ttft_s", "ttft_n")


def engine_rates(hist, now, short=12, long=600):
    """hist: [(ts, {counters})]. Current write/read rate (last ~short s), time to first token and cache hit over the last ~long s."""
    out = {"tok_s": None, "read_s": None, "ttft": None, "hit_pct": None}
    if len(hist) < 2:
        return out
    last_t, last = hist[-1]

    def base(sec):
        return next(((ts, c) for ts, c in hist if ts >= now - sec), hist[-1])

    def diff(c, k):
        if last.get(k) is None or c.get(k) is None:
            return None
        d = last[k] - c[k]
        return d if d >= 0 else None   # counter was reset (model restarted)
    ts, c = base(short)
    if ts == last_t:
        ts, c = hist[-2]
    dt = last_t - ts
    if dt > 0:
        for k, name in (("dec", "tok_s"), ("pre", "read_s")):
            d = diff(c, k)
            out[name] = round(d / dt, 1) if d is not None else None
    _, c = base(long)
    n, s = diff(c, "ttft_n"), diff(c, "ttft_s")
    if n and s is not None:
        out["ttft"] = round(s / n, 2)
    p, h = diff(c, "pre"), diff(c, "hit")
    if p is not None and h is not None and p + h > 0:
        out["hit_pct"] = round(100 * h / (p + h), 1)
    return out


def person_of(web, end_user, user_id, alias):
    """Whose a request is (same as litellm.PERSON): the web chat user for the web key, else the key's owner, else its alias."""
    if web:
        return "web:" + (end_user or "")
    if user_id:
        return user_id
    if alias:
        return "alias:" + alias
    return "anon"


def merge_people(parts):
    """Rows per (key, web user) with p and alias -> one row per person, busiest first.
    Sums n/pin/pout/fail/limited, keeps the latest 'last' and joins the keys' aliases."""
    out = {}
    for r in parts:
        x = out.get(r["p"])
        if x is None:
            x = out[r["p"]] = {"p": r["p"], "n": 0, "pin": 0, "pout": 0, "fail": 0, "limited": 0, "last": None, "_a": set()}
        for k in ("n", "pin", "pout", "fail", "limited"):
            x[k] += int(r.get(k) or 0)
        if r.get("last") and (x["last"] is None or r["last"] > x["last"]):
            x["last"] = r["last"]
        if r.get("alias"):
            x["_a"].add(r["alias"])
    rows = sorted(out.values(), key=lambda x: -x["n"])
    for x in rows:
        x["aliases"] = ",".join(sorted(x.pop("_a")))
    return rows


def log_latency_cache(r):
    """Time to first token and cache hit from LiteLLM's request log, for engines that don't report them.
    r: {n: streamed requests, ttft: their summed seconds to first token, pt: prompt tokens, ch: of those, read from cache}."""
    r = r or {}
    n, pt = r.get("n") or 0, r.get("pt") or 0
    return {"ttft": round(float(r["ttft"]) / n, 2) if n and r.get("ttft") is not None else None,
            "hit_pct": round(100.0 * float(r.get("ch") or 0) / pt, 1) if pt else None}


def parse_price_map(text, local_name, local_price):
    """'name=openrouter/name,name2=~close/model' -> {name: (openrouter name, is approximate)}"""
    out = {local_name: (local_price, False)}
    for part in (text or "").split(","):
        k, _, v = part.strip().partition("=")
        if k and v:
            out[k.strip()] = (v.strip().lstrip("~"), v.strip().startswith("~"))
    return out


def model_cost(pin, pout, price):
    if not price or price.get("in") is None:
        return None
    return round(pin / 1e6 * price["in"] + pout / 1e6 * price["out"], 4)


def check_models(selected, known):
    """Validates the model list from the request; at least one model, and all must be defined."""
    if selected is None:
        return list(known)
    if not isinstance(selected, list) or not selected:
        raise ValueError("En az bir model seçin")
    bad = [m for m in selected if m not in known]
    if bad:
        raise ValueError("Bilinmeyen model: " + str(bad[0])[:60])
    return [m for m in known if m in selected]


# --- Skills Hub archives -------------------------------------------------------
TEXT_SUFFIXES = (".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".py", ".sh", ".ps1", ".js", ".ts", ".mjs",
                 ".cjs", ".html", ".css", ".xml", ".csv", ".ini", ".cfg", ".sql", ".rb", ".go", ".rs", ".bat", ".cmd")


def archive_files(content, max_files=300, max_file=200_000, max_total=1_000_000):
    """List a skill archive (zip) for review: every entry with its size, text of readable files.
    Sizes come from the zip directory and reads are capped, so a crafted archive cannot exhaust memory."""
    import io
    import zipfile
    if not content:
        return []
    try:
        z = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        return [{"name": "(geçersiz arşiv)", "size": len(content), "text": None, "note": "bad"}]
    out, total = [], 0
    entries = [i for i in z.infolist() if not i.is_dir()]
    entries.sort(key=lambda i: (not i.filename.endswith("SKILL.md"), i.filename))
    for i in entries[:max_files]:
        f = {"name": i.filename, "size": i.file_size, "text": None, "note": None}
        exe = (i.external_attr >> 16) & 0o111
        if exe:
            f["note"] = "exec"
        if not i.filename.lower().endswith(TEXT_SUFFIXES) and "." in i.filename.rsplit("/", 1)[-1]:
            f["note"] = f["note"] or "binary"
        elif i.file_size > max_file or total + i.file_size > max_total:
            f["note"] = "large"
        else:
            with z.open(i) as fh:
                raw = fh.read(max_file + 1)
            total += len(raw)
            try:
                f["text"] = raw[:max_file].decode("utf-8")
            except UnicodeDecodeError:
                f["note"] = "binary"
        out.append(f)
    if len(entries) > max_files:
        out.append({"name": "… +%d" % (len(entries) - max_files), "size": 0, "text": None, "note": "more"})
    return out
