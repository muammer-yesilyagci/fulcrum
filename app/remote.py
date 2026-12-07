"""Managing remote models from the panel: add one, point an existing one to a new server / model, rotate its key, remove it.

Every change follows the same steps: back up config.yaml, .env and the compose file, write the change, recreate LiteLLM,
test the model through LiteLLM, and restore the backups if the model does not answer.
API keys are written only to .env (passed to LiteLLM as os.environ/VAR); they are never returned or logged."""
import os
import shutil
import time

import httpx

from . import cfgedit, jobs, litellm, logic, models, store
from .config import settings

SERVICE = "litellm"
DEFAULT_PROVIDER = "hosted_vllm"   # keeps reasoning_content, so /v1/messages returns thinking blocks
ENV_FILE = lambda: os.path.join(settings.compose_dir, ".env")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _write(p, text):
    # write in place: keeps the owner and permissions of the file (.env is usually 600)
    with open(p, "r+", encoding="utf-8") as f:
        f.seek(0)
        f.write(text)
        f.truncate()


def _files():
    return [settings.litellm_config, ENV_FILE(), settings.compose_file]


def _env_values():
    try:
        return logic.parse_env(_read(ENV_FILE()))
    except OSError:
        return {}


def _key_for(block):
    var = cfgedit.env_of(block)
    if var:
        return os.environ.get(var) or _env_values().get(var)
    k = (block or {}).get("params", {}).get("api_key")
    return k if k and k.lower() not in ("none", "ollama", "") else None


def managed():
    """Remote models in config.yaml that the panel can change (not the local Ollama model)."""
    out = []
    for b in cfgedit.blocks(_read(settings.litellm_config)):
        p, i = b["params"], b["info"]
        if b["name"] == settings.public_model or not p.get("api_base"):
            continue
        k = _key_for(b)
        out.append({"name": b["name"], "api_base": p["api_base"], "model": p.get("model", "").split("/", 1)[-1],
                    "provider": p.get("model", "").split("/", 1)[0] if "/" in p.get("model", "") else "",
                    "key_tail": k[-4:] if k and len(k) > 12 else None, "has_key": bool(k),
                    "ctx": _int(i.get("max_input_tokens")), "max_output": _int(i.get("max_output_tokens")),
                    "parallel": _int(p.get("max_parallel_requests")),
                    "vision": i.get("supports_vision") == "true", "tools": i.get("supports_function_calling") == "true",
                    "reasoning": i.get("supports_reasoning") == "true"})
    return out


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


# --- probe: what is running at an address ---------------------------------------------------------
def _root(base):
    return base[:-3] if base.endswith("/v1") else base


def _get(url, key, timeout=6):
    return httpx.get(url, timeout=timeout, headers={"Authorization": "Bearer " + key} if key else {})


def probe(api_base, key=None, current=None):
    """Reads what the server offers. key=None with current=<model name> uses that model's stored key."""
    base = cfgedit.check_base(api_base)
    if not base.endswith("/v1"):
        base += "/v1"
    if key:
        key = cfgedit.check_key(key)
    elif current:
        key = _key_for(cfgedit.find(_read(settings.litellm_config), current))
    root = _root(base)
    out = {"api_base": base, "engine": None, "models": [], "model": None, "ctx": None, "parallel": None,
           "vision": None, "tools": None, "drop_effort": False, "test": None}
    try:
        r = _get(base + "/models", key)
    except httpx.TimeoutException:
        raise RuntimeError("Sunucu cevap vermedi (zaman aşımı). Adres yanlış olabilir ya da sunucu bu makinenin IP adresine izin vermiyor.")
    except httpx.HTTPError as e:
        raise RuntimeError("Sunucuya bağlanılamadı: " + type(e).__name__)
    if r.status_code in (401, 403):
        raise RuntimeError("Sunucu anahtarı kabul etmedi (HTTP %d)." % r.status_code)
    if r.status_code != 200:
        raise RuntimeError("Model listesi alınamadı (HTTP %d)." % r.status_code)
    data = (r.json() or {}).get("data") or []
    out["models"] = [m.get("id") for m in data if m.get("id")][:50]
    if not out["models"]:
        raise RuntimeError("Sunucu hiç model bildirmedi.")
    first = data[0]
    out["model"] = first.get("id")
    out["ctx"] = _int(first.get("max_model_len")) or _int((first.get("meta") or {}).get("n_ctx_train"))
    if first.get("owned_by") == "vllm":
        out["engine"] = "vLLM"
    # llama.cpp
    try:
        p = _get(root + "/props", key)
        pj = p.json() if p.status_code == 200 else None
        if isinstance(pj, dict) and "total_slots" in pj:
            out["engine"] = "llama.cpp"
            out["parallel"] = _int(pj.get("total_slots"))
            out["vision"] = bool((pj.get("modalities") or {}).get("vision"))
            caps = pj.get("chat_template_caps") or {}
            if "supports_tools" in caps:
                out["tools"] = bool(caps["supports_tools"])
            if "medium" in (caps.get("reasoning_effort_rejected") or []):
                out["drop_effort"] = True
            n = _int((pj.get("default_generation_settings") or {}).get("n_ctx"))
            try:
                s = _get(root + "/slots", key)
                if s.status_code == 200 and isinstance(s.json(), list) and s.json():
                    n = _int(s.json()[0].get("n_ctx")) or n
            except Exception:
                pass
            out["ctx"] = n or out["ctx"]
    except Exception:
        pass
    # SGLang
    if not out["engine"]:
        try:
            g = _get(root + "/get_server_info", key)
            if g.status_code == 200 and isinstance(g.json(), dict):
                out["engine"] = "SGLang"
                out["parallel"] = _int(g.json().get("max_running_requests"))
                out["ctx"] = out["ctx"] or _int(g.json().get("context_length"))
        except Exception:
            pass
    out["test"] = direct_test(base, key, out["model"])
    return out


def direct_test(base, key, model_id):
    t0 = time.time()
    try:
        r = httpx.post(base + "/chat/completions", timeout=120, headers={"Authorization": "Bearer " + key} if key else {},
                       json={"model": model_id, "max_tokens": 4096, "messages": [{"role": "user", "content": "Reply with only the word OK."}]})
    except httpx.HTTPError as e:
        return {"ok": False, "error": type(e).__name__}
    if r.status_code != 200:
        return {"ok": False, "error": "HTTP %d: %s" % (r.status_code, r.text[:160])}
    msg = ((r.json().get("choices") or [{}])[0]).get("message") or {}
    return {"ok": True, "text": (msg.get("content") or "").strip()[:80], "thinking": bool(msg.get("reasoning_content")),
            "seconds": round(time.time() - t0, 1)}


# --- applying -----------------------------------------------------------------------------------------
def _backup():
    for p in _files():
        shutil.copy2(p, p + ".fulcrum-bak")


def _restore():
    for p in _files():
        if os.path.exists(p + ".fulcrum-bak"):
            _write(p, _read(p + ".fulcrum-bak"))


def _recreate():
    jobs._step("LiteLLM yeniden başlatılıyor (~30 sn, istekler kesilir)")
    jobs._compose("up", "-d", "--force-recreate", "--no-deps", SERVICE)
    if not litellm.alive():
        raise RuntimeError("LiteLLM açılmadı")


def _refresh(*names):
    models._keys["t"] = 0
    models._cache["t"] = 0
    for n in names:
        if n:
            for d in (models._nometrics, models._noslots, models._slots, models._hist, models._info):
                d.pop(n, None)


def _rollback(why):
    jobs._step("Sorun var, eski ayara dönülüyor: " + why[:120])
    _restore()
    try:
        _recreate()
        return why
    except Exception as e:
        return why + " · eski ayar yüklenirken hata: " + str(e)[:100]


def _check_server(base, key, model_id):
    jobs._step("Sunucu doğrudan deneniyor")
    t = direct_test(base, key, model_id)
    if not t["ok"]:
        raise RuntimeError("Sunucu modelle cevap vermedi: " + t["error"])


def _verify(name, tools):
    """Tests through LiteLLM. Returns (fatal error or None, notes)."""
    jobs._step("LiteLLM üzerinden deneniyor")
    err = litellm.try_model(name, "chat")
    if err:
        return err, []
    notes = []
    if tools:
        e = litellm.try_model(name, "tools")
        if e:
            notes.append("araç çağrısı testi başarısız: " + e[:80])
    e = litellm.try_model(name, "messages")
    if e:
        notes.append("Anthropic biçimi (/v1/messages) başarısız: " + e[:100])
    return None, notes


def apply(spec, user):
    """spec: name (existing model or None for a new one), new_name, api_base, model, key (optional), ctx, parallel,
    max_output, vision, tools, reasoning, drop_effort."""
    cur = spec.get("name") or None
    new = cfgedit.check_name(spec.get("new_name") or cur, "model adı")
    model_id = cfgedit.check_name(spec.get("model"), "model kimliği")
    base = cfgedit.check_base(spec.get("api_base"))
    key = cfgedit.check_key(spec["key"]) if spec.get("key") else None
    ctx = int(spec.get("ctx") or 0)
    par = int(spec.get("parallel") or 0)
    mo = int(spec.get("max_output") or 32768)
    if not (1024 <= ctx <= 10_000_000) or not (0 <= par <= 1024) or not (256 <= mo <= 1_000_000):
        raise ValueError("geçersiz değer")
    text = _read(settings.litellm_config)
    b = cfgedit.find(text, cur) if cur else None
    if cur and not b:
        raise ValueError("Model config.yaml içinde yok: " + cur)
    if new == settings.public_model or cur == settings.public_model:
        raise ValueError("Yerel model buradan değiştirilemez")
    if new != cur and cfgedit.find(text, new):
        raise ValueError("Bu adda bir model zaten var: " + new)
    jobs._start("remote", _apply, cur, new, model_id, base, key, ctx, par, mo, spec, user)


def _apply(cur, new, model_id, base, key, ctx, par, mo, spec, user):
    text, env_text, compose = _read(settings.litellm_config), _read(ENV_FILE()), _read(settings.compose_file)
    b = cfgedit.find(text, cur) if cur else None
    var = cfgedit.env_of(b)
    use_key = key or _key_for(b)
    _check_server(base, use_key, model_id)
    params = {"model": ((b and b["params"].get("model", "").split("/", 1)[0]) if b and "/" in b["params"].get("model", "") else DEFAULT_PROVIDER) + "/" + model_id,
              "api_base": base}
    if key:
        if not var:
            var = cfgedit.env_var_for(new, set(logic.parse_env(env_text)))
        env_text = cfgedit.set_env(env_text, var, key)
        compose, _ = cfgedit.compose_pass_env(compose, SERVICE, var)
        params["api_key"] = "os.environ/" + var
    elif not b:
        params["api_key"] = "none"
    if par:
        params["max_parallel_requests"] = par
    if not b:
        params.update(timeout=900, stream_timeout=900)
    if spec.get("drop_effort") and "additional_drop_params" not in (b or {}).get("params", {}):
        params["additional_drop_params"] = ["reasoning_effort"]
    info = {"max_input_tokens": ctx, "max_output_tokens": mo, "supports_function_calling": bool(spec.get("tools")),
            "supports_reasoning": bool(spec.get("reasoning")), "supports_vision": bool(spec.get("vision"))}
    if not b:
        # same symbolic price as the other models, so budgets keep working as token quotas
        ref = next((x["info"] for x in cfgedit.blocks(text) if x["info"].get("input_cost_per_token")), None)
        if ref:
            info = {"input_cost_per_token": float(ref["input_cost_per_token"]),
                    "output_cost_per_token": float(ref.get("output_cost_per_token") or ref["input_cost_per_token"]), **info}
    text = cfgedit.upsert(text, cur or new, params, info, new_name=new,
                          comment=None if b else "added by Fulcrum %s" % time.strftime("%Y-%m-%d"))
    if cur and new != cur:
        text = cfgedit.rename_in_lists(text, cur, new)
    jobs._step("Yedek alınıyor, ayar yazılıyor")
    _backup()
    _write(settings.litellm_config, text)
    _write(ENV_FILE(), env_text)
    _write(settings.compose_file, compose)
    result, notes = "applied", []
    try:
        _recreate()
        err, notes = _verify(new, spec.get("tools"))
        if err:
            raise RuntimeError(err)
        if any("reasoning_effort" in n for n in notes) and "additional_drop_params" not in params:
            jobs._step("Model reasoning_effort değerini kabul etmiyor; bu parametre düşürülüyor")
            _write(settings.litellm_config, cfgedit.upsert(_read(settings.litellm_config), new, {"additional_drop_params": ["reasoning_effort"]}, {}))
            _recreate()
            err, notes = _verify(new, spec.get("tools"))
            if err:
                raise RuntimeError(err)
            notes.append("reasoning_effort düşürüldü")
    except Exception as e:
        result, notes = "rolled_back", [_rollback(str(e))]
    if result == "applied" and cur and new != cur:
        jobs._step("Erişim izinleri yeni ada taşınıyor")
        try:
            done, skipped = litellm.move_model_access(cur, new)
            notes.append("%d izin taşındı%s" % (done, ", %d atlandı" % skipped if skipped else ""))
        except Exception as e:
            notes.append("izinler taşınamadı: " + str(e)[:100])
    if result == "applied" and not cur:
        notes.append("yeni model: Kullanıcılar sayfasından kimlerin kullanacağını seçin")
    _refresh(cur, new)
    note = " · ".join(notes)
    store.audit(user, "remote-model", "%s%s -> %s @ %s: %s%s" % (cur + " -> " if cur and cur != new else "", new, model_id, base,
                                                                  result, " (" + note + ")" if note else ""))
    jobs._step("Bitti")
    return {"result": result, "note": note}


def rotate_key(name, key, user):
    key = cfgedit.check_key(key)
    b = cfgedit.find(_read(settings.litellm_config), cfgedit.check_name(name))
    if not b or name == settings.public_model or not b["params"].get("api_base"):
        raise ValueError("Uzak model bulunamadı: " + name)
    jobs._start("remote", _rotate, name, key, user)


def _rotate(name, key, user):
    text, env_text, compose = _read(settings.litellm_config), _read(ENV_FILE()), _read(settings.compose_file)
    b = cfgedit.find(text, name)
    base = b["params"]["api_base"].rstrip("/")
    _check_server(base, key, b["params"].get("model", "").split("/", 1)[-1])
    var = cfgedit.env_of(b) or cfgedit.env_var_for(name, set(logic.parse_env(env_text)))
    env_text = cfgedit.set_env(env_text, var, key)
    compose, _ = cfgedit.compose_pass_env(compose, SERVICE, var)
    if cfgedit.env_of(b) != var:
        text = cfgedit.upsert(text, name, {"api_key": "os.environ/" + var}, {})
    jobs._step("Yedek alınıyor, anahtar yazılıyor")
    _backup()
    _write(settings.litellm_config, text)
    _write(ENV_FILE(), env_text)
    _write(settings.compose_file, compose)
    result, note = "applied", ""
    try:
        _recreate()
        err, _ = _verify(name, False)
        if err:
            raise RuntimeError(err)
    except Exception as e:
        result, note = "rolled_back", _rollback(str(e))
    _refresh(name)
    store.audit(user, "remote-key", "%s: %s%s" % (name, result, " (" + note + ")" if note else ""))
    jobs._step("Bitti")
    return {"result": result, "note": note}


def remove(name, user):
    b = cfgedit.find(_read(settings.litellm_config), cfgedit.check_name(name))
    if not b or name == settings.public_model or not b["params"].get("api_base"):
        raise ValueError("Uzak model bulunamadı: " + name)
    jobs._start("remote", _remove, name, user)


def _remove(name, user):
    text = cfgedit.rename_in_lists(cfgedit.remove(_read(settings.litellm_config), name), name, None)
    jobs._step("Yedek alınıyor, model kaldırılıyor")
    _backup()
    _write(settings.litellm_config, text)
    result, notes = "applied", []
    try:
        _recreate()
    except Exception as e:
        result, notes = "rolled_back", [_rollback(str(e))]
    if result == "applied":
        try:
            done, skipped = litellm.move_model_access(name, None)
            notes.append("%d izinden çıkarıldı%s" % (done, ", %d atlandı" % skipped if skipped else ""))
        except Exception as e:
            notes.append("izinler temizlenemedi: " + str(e)[:100])
    _refresh(name)
    note = " · ".join(notes)
    store.audit(user, "remote-remove", "%s: %s%s" % (name, result, " (" + note + ")" if note else ""))
    jobs._step("Bitti")
    return {"result": result, "note": note}
