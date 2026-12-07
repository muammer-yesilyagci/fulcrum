"""Fulcrum - FastAPI application."""
import json
import re
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import jobs, litellm, logic, models, pricing, remote, sources, store
from .config import settings

VERSION = "1.8.0"
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Fulcrum", docs_url=None, redoc_url=None, openapi_url=None)
if not settings.panel_secret or len(settings.panel_secret) < 32:
    raise SystemExit("PANEL_SECRET en az 32 karakter olmali")
app.add_middleware(SessionMiddleware, secret_key=settings.panel_secret, session_cookie="zdai_panel",
                   max_age=settings.session_hours * 3600, same_site="strict", https_only=False)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# --- login ------------------------------------------------------------------------
_fails = {}


def user(request: Request):
    u = request.session.get("u")
    if not u or request.session.get("exp", 0) < time.time():
        raise HTTPException(401, "Giriş gerekli")
    return u


def writer(request: Request, u=Depends(user)):
    # CSRF: mutating requests must carry a custom header (a browser can't add it cross-site)
    if request.headers.get("x-panel") != "1":
        raise HTTPException(403, "Geçersiz istek")
    return u


@app.post("/api/login")
async def login(request: Request):
    ip = request.client.host if request.client else "?"
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < 300]
    if len(recent) >= 5:
        raise HTTPException(429, "Çok fazla deneme. 5 dakika sonra tekrar deneyin.")
    body = await request.json()
    if body.get("user") == settings.panel_user and logic.verify_password(body.get("password", ""), settings.panel_password_hash):
        request.session.clear()
        request.session.update(u=settings.panel_user, exp=now + settings.session_hours * 3600)
        _fails.pop(ip, None)
        store.audit(settings.panel_user, "login", ip)
        return {"ok": True}
    _fails[ip] = recent + [now]
    raise HTTPException(401, "Kullanıcı adı veya şifre hatalı")


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(u=Depends(user)):
    return {"user": u, "version": VERSION, "model": settings.public_model, "models": models.names()}


# --- live status --------------------------------------------------------------------
@app.get("/api/live")
def live(u=Depends(user)):
    l = dict(jobs.live)
    l["minutes"] = jobs.minutes_last_hour()
    l["config"] = jobs.current_config()
    l["model"] = settings.public_model
    l["remote"] = models.remote_list()
    l["version"] = VERSION
    l["gpu_temp_warn"] = settings.gpu_temp_warn
    l["job"] = {k: jobs.job[k] for k in ("kind", "state", "step", "error")}
    return l


@app.get("/api/live/extra")
def live_extra(model: str = "", u=Depends(user)):
    out = {}
    try:
        out["active"] = litellm.recent_active(5, model[:100] or None)
        out["recent"] = litellm.recent_requests(8, model[:100] or None)
    except Exception as e:
        out["db_error"] = str(e)[:200]
    out["services"] = sources.services(with_stats=False)
    # likely owner of stuck requests: requests that arrived when the request started
    return out


@app.post("/api/live/dismiss")
async def dismiss(request: Request, u=Depends(writer)):
    b = await request.json()
    jobs.tracker.dismiss(int(b["slot"]), b["task"])
    return {"ok": True}


# --- usage ---------------------------------------------------------------------------
PERIODS = ("today", "7d", "30d", "week", "month")


def _period(p):
    if p not in PERIODS:
        raise HTTPException(400, "geçersiz dönem")
    return p


@app.get("/api/usage")
def usage(period: str = "7d", model: str = "", u=Depends(user)):
    p = _period(period)
    m = model[:100] or None
    return {"summary": litellm.summary(p, m), "series": litellm.hourly(p, m) if p == "today" else litellm.daily(p, m),
            "people": litellm.per_person(p, model=m), "models": litellm.by_model(p)}


# --- users and keys ----------------------------------------------------------------------
@app.get("/api/users")
def users(u=Depends(user)):
    data = litellm.users_and_keys()
    data["models"] = models.names()
    data["attention"] = litellm.attention()
    try:
        data["webui"] = sources.webui_users()
    except Exception as e:
        data["webui"] = []
        data["webui_error"] = str(e)[:200]
    return data


def _do(u, action, detail, fn):
    try:
        res = fn()
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))
    store.audit(u, action, detail)
    return res if isinstance(res, dict) else {"ok": True, "result": res}


def _budget(v):
    try:
        return logic.parse_budget(v)
    except (TypeError, ValueError):
        raise HTTPException(400, "Değer aralık dışında")


def _models(body):
    try:
        return logic.check_models(body.get("models"), models.names())
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/users/invite")
async def invite(request: Request, u=Depends(writer)):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    role = body.get("role") or "internal_user"
    if "@" not in email or len(email) > 200:
        raise HTTPException(400, "Geçerli bir e-posta girin")
    if role not in litellm.INVITE_ROLES:
        raise HTTPException(400, "Geçersiz rol")
    ms = _models(body)
    return _do(u, "invite", "%s %s %s" % (email, role, ",".join(ms)), lambda: litellm.invite(email, role, ms))


@app.post("/api/users/{user_id}/renew-invite")
def renew(user_id: str, u=Depends(writer)):
    return _do(u, "renew-invite", user_id, lambda: litellm.renew_invite(user_id))


@app.post("/api/users/{user_id}/limits")
async def limits(user_id: str, request: Request, u=Depends(writer)):
    b = await request.json()
    par, rpm = int(b["parallel"]), int(b["rpm"])
    bud = _budget(b.get("budget_m"))
    if not (1 <= par <= 12 and 1 <= rpm <= 1000):
        raise HTTPException(400, "Değerler aralık dışında")
    return _do(u, "limits", "%s par=%d rpm=%d budget=%s" % (user_id, par, rpm, "sınırsız" if bud is None else "%sM" % bud),
               lambda: litellm.set_user_limits(user_id, par, rpm, bud))


@app.post("/api/users/{user_id}/models")
async def user_models(user_id: str, request: Request, u=Depends(writer)):
    ms = _models(await request.json())
    return _do(u, "models", "%s %s" % (user_id, ",".join(ms)), lambda: litellm.set_user_models(user_id, ms))


@app.post("/api/users/{user_id}/role")
async def role(user_id: str, request: Request, u=Depends(writer)):
    r = (await request.json()).get("role")
    return _do(u, "role", "%s %s" % (user_id, r), lambda: litellm.set_role(user_id, r))


@app.post("/api/users/{user_id}/delete")
def del_user(user_id: str, u=Depends(writer)):
    return _do(u, "delete-user", user_id, lambda: litellm.delete_user(user_id))


@app.post("/api/users/{user_id}/keys")
async def add_key(user_id: str, request: Request, u=Depends(writer)):
    b = await request.json()
    alias = (b.get("alias") or "").strip()
    if not alias or len(alias) > 60:
        raise HTTPException(400, "Anahtar adı girin")
    ms = _models(b)
    bud = _budget(b.get("budget_m", 100))
    return _do(u, "new-key", "%s %s %s" % (user_id, alias, ",".join(ms)),
               lambda: litellm.new_key(user_id, alias, int(b.get("parallel", 2)), int(b.get("rpm", 30)), bud, ms))


@app.post("/api/keys/{token}/block")
def block(token: str, u=Depends(writer)):
    return _do(u, "block-key", token[-6:], lambda: litellm.block_key(token, True))


@app.post("/api/keys/{token}/unblock")
def unblock(token: str, u=Depends(writer)):
    return _do(u, "unblock-key", token[-6:], lambda: litellm.block_key(token, False))


@app.post("/api/keys/{token}/delete")
def del_key(token: str, u=Depends(writer)):
    return _do(u, "delete-key", token[-6:], lambda: litellm.delete_key(token))


@app.post("/api/keys/{token}/budget")
async def key_budget(token: str, request: Request, u=Depends(writer)):
    bud = _budget((await request.json()).get("budget_m"))
    return _do(u, "key-budget", "%s %s" % (token[-6:], "sınırsız" if bud is None else "%sM" % bud), lambda: litellm.set_key_budget(token, bud))


@app.post("/api/webui/{user_id}/approve")
def approve(user_id: str, u=Depends(writer)):
    return _do(u, "webui-approve", user_id, lambda: sources.webui_set_role(user_id, "user"))


@app.post("/api/webui/{user_id}/reject")
def reject(user_id: str, u=Depends(writer)):
    return _do(u, "webui-reject", user_id, lambda: sources.webui_delete_pending(user_id))


def _skill_id(submission_id):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", submission_id):
        raise HTTPException(400, "Geçersiz talep")
    return submission_id


@app.get("/api/skills/{submission_id}")
def skill_detail(submission_id: str, u=Depends(user)):
    try:
        return litellm.skill_detail(_skill_id(submission_id))
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/skills/{submission_id}/approve")
async def skill_approve(submission_id: str, request: Request, u=Depends(writer)):
    sid = _skill_id(submission_id)
    name = (await request.json()).get("name") or sid
    return _do(u, "skill-approve", name, lambda: litellm.skill_review(sid, True))


@app.post("/api/skills/{submission_id}/reject")
async def skill_reject(submission_id: str, request: Request, u=Depends(writer)):
    sid = _skill_id(submission_id)
    body = await request.json()
    reason = (body.get("reason") or "").strip()[:500] or None
    return _do(u, "skill-reject", "%s%s" % (body.get("name") or sid, " · " + reason if reason else ""),
               lambda: litellm.skill_review(sid, False, reason))


# --- services and model ------------------------------------------------------------------
@app.get("/api/services")
def services(u=Depends(user)):
    out = {"services": sources.services(), "host": sources.host_stats(), "config": jobs.current_config(),
           "gpu": jobs.live.get("gpu"), "ollama_version": sources.ollama_version(),
           "remote": models.remote_list(), "gpu_temp_warn": settings.gpu_temp_warn}
    try:
        out["model"] = sources.ollama_ps()
    except Exception as e:
        out["model"] = []
        out["model_error"] = str(e)[:200]
    return out


@app.get("/api/services/{name}/logs")
def logs(name: str, u=Depends(user)):
    try:
        return {"lines": sources.service_logs(name)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/services/{name}/restart")
def restart(name: str, u=Depends(writer)):
    return _do(u, "restart", name, lambda: sources.restart_service(name))


@app.get("/api/model/estimate")
def estimate(slots: int, ctx: int, u=Depends(user)):
    return logic.estimate_vram(slots, ctx, settings.gpu_mem_total_gb)


@app.get("/api/model/history")
def model_history(u=Depends(user)):
    return {"current": jobs.current_config(),
            "history": store.query("select * from config_history order by id desc limit 20")}


@app.post("/api/model/apply")
async def apply(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        jobs.apply_config(int(b["slots"]), int(b["ctx"]), u)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# --- remote models (add / change / key / remove) -----------------------------------------------
@app.get("/api/remote")
def remote_models(u=Depends(user)):
    try:
        return {"models": remote.managed()}
    except OSError as e:
        raise HTTPException(400, "config.yaml okunamadı: " + str(e)[:100])


@app.post("/api/remote/probe")
async def remote_probe(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        return remote.probe(b.get("api_base"), b.get("key") or None, b.get("name") or None)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/remote/apply")
async def remote_apply(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        remote.apply(b, u)
    except (RuntimeError, ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/remote/key")
async def remote_key(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        remote.rotate_key(b.get("name") or "", b.get("key") or "", u)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/remote/remove")
async def remote_remove(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        remote.remove(b.get("name") or "", u)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/job")
def job(u=Depends(user)):
    return jobs.job


# --- test ---------------------------------------------------------------------------
@app.get("/api/bench")
def bench_list(u=Depends(user)):
    rows = store.query("select * from bench order by id desc limit 20")
    for r in rows:
        r["data"] = json.loads(r["data"])
    return {"runs": rows}


@app.post("/api/bench")
async def bench_start(request: Request, u=Depends(writer)):
    b = await request.json()
    try:
        jobs.start_bench(bool(b.get("parallel")), u)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/playground")
async def playground(request: Request, u=Depends(writer)):
    b = await request.json()
    prompt = (b.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(400, "Soru boş")
    try:
        return jobs.playground(prompt, b.get("think", "low"), int(b.get("max_tokens", 2000)), b.get("model"))
    except Exception as e:
        raise HTTPException(502, "Model cevap vermedi: " + str(e)[:200])


# --- report --------------------------------------------------------------------------
@app.get("/api/report")
def report(period: str = "month", u=Depends(user)):
    p = _period(period)
    data = litellm.report(p)
    start = data["start"]
    import datetime as dt
    ts0 = int(dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc).timestamp())
    s = store.query("""select count(*) n, avg(busy_avg) busy, sum(ollama_up) up from samples where ts >= ?""", (ts0,))[0]
    cfg = jobs.current_config()
    data["uptime_pct"] = round(100 * (s["up"] or 0) / s["n"], 1) if s["n"] else None
    data["avg_busy_pct"] = round(100 * (s["busy"] or 0) / (cfg["slots"] or 1)) if s["n"] else None
    peak = store.query("""select strftime('%w', ts, 'unixepoch', 'localtime') wd, strftime('%H', ts, 'unixepoch', 'localtime') h,
                          avg(busy_avg) b from samples where ts >= ? group by 1,2 order by b desc limit 1""", (ts0,))
    data["peak"] = {"weekday": int(peak[0]["wd"]), "hour": int(peak[0]["h"]),
                    "busy_pct": round(100 * peak[0]["b"] / (cfg["slots"] or 1))} if peak and peak[0]["b"] else None
    prices = pricing.get_prices()
    up = {r["model"]: r for r in store.query("select model, count(*) n, sum(up) up from remote_samples where ts >= ? group by 1", (ts0,))}
    ms = litellm.by_model(p)
    for m in ms:
        m["price"] = prices.get(m["name"])
        m["cost"] = logic.model_cost(m["pin"], m["pout"], m["price"])
        r = up.get(m["name"])
        m["uptime_pct"] = data["uptime_pct"] if m["name"] == settings.public_model else \
            round(100 * (r["up"] or 0) / r["n"], 1) if r and r["n"] else None
    data["models"] = ms
    known = [m["cost"] for m in ms if m["cost"] is not None]
    data["cost"] = round(sum(known), 2) if known else None
    data["unpriced"] = [m["name"] for m in ms if m["cost"] is None]
    return data


@app.get("/api/audit")
def audit(u=Depends(user)):
    return {"rows": store.query("select * from audit order by id desc limit 100")}


# --- page ------------------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.on_event("startup")
def startup():
    store.db()
    jobs.start_sampler()
    jobs.start_autoload()
    models.start()
