"""LiteLLM: usage logs (Postgres, read-only queries) and the management API (master key)."""
import datetime as dt
import ipaddress
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
from psycopg.rows import dict_row

from . import logic
from .config import settings

TZ = settings.timezone
LOCAL = "(s.\"startTime\" at time zone 'UTC' at time zone '%s')" % TZ


def _q(sql, args=None):
    with psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=5) as c:
        with c.cursor() as cur:
            cur.execute(sql, args or {})
            return cur.fetchall()


def web_key_hash():
    rows = _q('select token from "LiteLLM_VerificationToken" where key_alias=%(a)s limit 1', {"a": settings.web_key_alias})
    return rows[0]["token"] if rows else ""


def emails():
    return {r["user_id"]: (r["user_email"] or r["user_id"]) for r in _q('select user_id, user_email from "LiteLLM_UserTable"')}


# "Whose" each request is: e-mail for web chat (if the Open WebUI user header is present), otherwise the key owner
PERSON = """case when s.api_key = %(web)s then 'web:' || coalesce(nullif(s.end_user,''), '')
              when coalesce(s.metadata->>'user_api_key_user_id','') <> '' then s.metadata->>'user_api_key_user_id'
              when coalesce(s.metadata->>'user_api_key_alias','') <> '' then 'alias:' || (s.metadata->>'user_api_key_alias')
              else 'anon' end"""
ERRMSG = "coalesce(s.metadata->'error_information'->>'error_message','')"

# Reading s.metadata is slow (a few KB compressed per request, ~2 s per field over a week of logs), so period queries group by
# the key hash instead and _owners() maps each key to its owner: the same person PERSON gives, without touching metadata.
# web: end_user only matters for the web chat key.
KEY_EU = "s.api_key k, case when s.api_key = %(web)s then coalesce(s.end_user,'') else '' end eu"
_owner_cache = {}  # api_key hash -> (time, (user_id, alias))


def _owners(keys):
    """{key hash: (user_id, alias)} from the key table; keys deleted since then from their latest request's metadata."""
    now = time.time()
    miss = [k for k in keys if k and now - _owner_cache.get(k, (0,))[0] > 600]
    if miss:
        for r in _q('select token, user_id, key_alias from "LiteLLM_VerificationToken" where token = any(%(k)s)', {"k": miss}):
            _owner_cache[r["token"]] = (now, (r["user_id"] or "", r["key_alias"] or ""))
        rest = [k for k in miss if now - _owner_cache.get(k, (0,))[0] > 600]
        if rest:
            for r in _q("""select k, x.u, x.a from unnest(%(k)s::text[]) k, lateral (
                             select s.metadata->>'user_api_key_user_id' u, s.metadata->>'user_api_key_alias' a
                             from "LiteLLM_SpendLogs" s where s.api_key = k
                             order by coalesce(s.metadata->>'user_api_key_user_id', '') <> '' desc, s."startTime" desc limit 1) x""",
                        {"k": rest}):
                _owner_cache[r["k"]] = (now, (r["u"] or "", r["a"] or ""))
    return {k: _owner_cache[k][1] if k in _owner_cache else ("", "") for k in keys}


def _with_person(rows, web):
    """Adds p (as PERSON would) and alias (the key's alias) to rows grouped by KEY_EU."""
    own = _owners(sorted({r["k"] for r in rows if r["k"] and r["k"] != web}))
    for r in rows:
        uid, alias = own.get(r["k"], ("", ""))
        r["p"] = logic.person_of(r["k"] == web and bool(web), r["eu"], uid, alias)
        r["alias"] = alias
    return rows


def _range(period):
    now = dt.datetime.now(dt.timezone.utc)
    if period == "today":
        local_now = now.astimezone(_tz())
        start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
        prev = start - dt.timedelta(days=1)
    elif period == "30d":
        start = now - dt.timedelta(days=30)
        prev = start - dt.timedelta(days=30)
    elif period == "month":
        local_now = now.astimezone(_tz())
        start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
        prev = (start - dt.timedelta(days=1)).astimezone(_tz()).replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
    elif period == "week":
        local_now = now.astimezone(_tz())
        monday = (local_now - dt.timedelta(days=local_now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        start = monday.astimezone(dt.timezone.utc)
        prev = start - dt.timedelta(days=7)
    else:  # 7d
        start = now - dt.timedelta(days=7)
        prev = start - dt.timedelta(days=7)
    naive = lambda d: d.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return naive(start), naive(now), naive(prev)


def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(TZ)


def person_label(p, em):
    if p.startswith("web:"):
        return ("Web · " + p[4:]) if p[4:] else "Web sohbet (kişi bilgisi yok)"
    if p.startswith("alias:"):
        return "Anahtar: " + p[6:]
    if p == "anon":
        return "Geçersiz / anahtarsız istek"
    if p == "default_user_id":
        return "Yönetici anahtarı (master key)"
    return em.get(p) or (p + " (silinmiş kullanıcı)")


def real_user_ids():
    """LiteLLM users eligible for the people count (excluding the master key; deleted users are not in the table anyway)."""
    return {r["user_id"] for r in _q("""select user_id from "LiteLLM_UserTable" where user_id <> 'default_user_id'""")}


MF = " and (%(mf)s::text is null or s.model_group = %(mf)s::text) "


def summary(period, model=None):
    start, end, prev = _range(period)
    web = web_key_hash()
    sql = """select count(*) n, coalesce(sum(prompt_tokens),0) pin, coalesce(sum(completion_tokens),0) pout,
               count(*) filter (where s.api_key = %(web)s) web_n,
               count(*) filter (where s.status = 'failure') fail,
               count(*) filter (where s.status = 'failure' and (""" + ERRMSG + """ ilike any(array['%%rate limit%%','%%parallel%%','%%budget%%','%%429%%']))) limited
             from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s and s."startTime" < %(b)s """ + MF + """"""
    cur = _q(sql, {"mf": model, "web": web, "a": start, "b": end})[0]
    before = _q(sql, {"mf": model, "web": web, "a": prev, "b": start})[0]
    cur["prev_n"] = before["n"]
    by = {}
    for r in _with_person(_q("""select """ + KEY_EU + """, count(*) n from "LiteLLM_SpendLogs" s
                                where s."startTime" >= %(a)s and s."startTime" < %(b)s """ + MF + """ group by 1,2""",
                             {"mf": model, "web": web, "a": start, "b": end}), web):
        by[r["p"]] = by.get(r["p"], 0) + r["n"]
    persons = [{"p": p, "n": n} for p, n in by.items()]
    ids = real_user_ids()
    real = [r for r in persons if logic.is_real_person(r["p"], ids)]
    cur["people"] = len(real)
    cur["web_people"] = sum(1 for r in real if r["p"].startswith("web:"))
    cur["api_people"] = cur["people"] - cur["web_people"]
    # Requests not attributable to a person: test keys, master key, deleted users, anonymous web, keyless
    cur["system_n"] = sum(r["n"] for r in persons if not logic.is_real_person(r["p"], ids))
    return cur


def daily(period, model=None):
    start, end, _ = _range(period)
    web = web_key_hash()
    rows = _q("""select date_trunc('day', """ + LOCAL + """)::date d,
                   count(*) filter (where s.api_key <> %(web)s) api, count(*) filter (where s.api_key = %(web)s) web
                 from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s and s."startTime" < %(b)s """ + MF + """ group by 1 order by 1""",
              {"mf": model, "web": web, "a": start, "b": end})
    by = {r["d"]: r for r in rows}
    days = []
    first = (start.replace(tzinfo=dt.timezone.utc).astimezone(_tz())).date()
    last = (end.replace(tzinfo=dt.timezone.utc).astimezone(_tz())).date()
    d = first
    while d <= last:
        r = by.get(d, {"api": 0, "web": 0})
        days.append({"date": d.isoformat(), "api": r["api"], "web": r["web"]})
        d += dt.timedelta(days=1)
    return days


def hourly(period, model=None):
    """Hourly request count (for the Today view)."""
    start, end, _ = _range(period)
    web = web_key_hash()
    rows = _q("""select extract(hour from """ + LOCAL + """)::int h,
                   count(*) filter (where s.api_key <> %(web)s) api, count(*) filter (where s.api_key = %(web)s) web
                 from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s and s."startTime" < %(b)s """ + MF + """ group by 1 order by 1""",
              {"mf": model, "web": web, "a": start, "b": end})
    by = {r["h"]: r for r in rows}
    return [{"date": "%02d" % h, "api": by.get(h, {}).get("api", 0), "web": by.get(h, {}).get("web", 0)} for h in range(24)]


def per_person(period, limit=200, model=None):
    start, end, _ = _range(period)
    web = web_key_hash()
    parts = _with_person(_q("""select """ + KEY_EU + """, count(*) n, coalesce(sum(prompt_tokens),0) pin, coalesce(sum(completion_tokens),0) pout,
                   count(*) filter (where s.status='failure') fail,
                   count(*) filter (where s.status='failure' and (""" + ERRMSG + """ ilike any(array['%%rate limit%%','%%parallel%%','%%budget%%','%%429%%']))) limited,
                   max(s."startTime") last
                 from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s and s."startTime" < %(b)s """ + MF + """
                 group by 1,2""", {"mf": model, "web": web, "a": start, "b": end}), web)
    rows = logic.merge_people(parts)[:limit]
    em = emails()
    quotas = quota_by_user()
    ids = real_user_ids()
    out = []
    for r in rows:
        p = r["p"]
        q = quotas.get(p)
        out.append({"id": p, "name": person_label(p, em), "web": p.startswith("web:"),
                    "system": not logic.is_real_person(p, ids),
                    "keys": ", ".join(a for a in (r["aliases"] or "").split(",") if a and a != settings.web_key_alias),
                    "requests": r["n"], "tokens": r["pin"] + r["pout"], "fail": r["fail"], "limited": r["limited"],
                    "last": r["last"].replace(tzinfo=dt.timezone.utc).isoformat() if r["last"] else None,
                    "quota_pct": q})
    return out


def quota_by_user():
    """User -> highest quota usage percentage among their keys."""
    rows = _q("""select user_id, max(case when max_budget > 0 then 100.0 * spend / max_budget end) pct
                 from "LiteLLM_VerificationToken" where user_id is not null and key_alias is not null group by 1""")
    return {r["user_id"]: (round(r["pct"]) if r["pct"] is not None else None) for r in rows}


def recent_active(minutes=5, model=None):
    web = web_key_hash()
    rows = _q("""select distinct on (""" + PERSON + """) """ + PERSON + """ p, s.metadata->>'user_agent' ua,
                   s.metadata->>'user_api_key_alias' alias, s."startTime" t
                 from "LiteLLM_SpendLogs" s where s."startTime" > (now() at time zone 'UTC') - make_interval(mins => %(m)s)""" + MF + """
                 order by """ + PERSON + """, s."startTime" desc""", {"mf": model, "web": web, "m": minutes})
    em = emails()
    out = []
    for r in rows:
        if r["p"] == "anon":
            continue
        tool, _ = logic.classify_tool(r["ua"], r["alias"], settings.web_key_alias)
        out.append({"name": person_label(r["p"], em), "tool": tool})
    return out


def latency_cache(model, minutes=10):
    """Last `minutes` of successful requests to one model: streamed request count and summed time to first token
    (a non-streamed request's first token is logged at its end, so those are left out), prompt and cached prompt tokens."""
    rows = _q("""select count(*) filter (where s."completionStartTime" < s."endTime") n,
                   sum(extract(epoch from s."completionStartTime" - s."startTime"))
                       filter (where s."completionStartTime" < s."endTime") ttft,
                   coalesce(sum(s.prompt_tokens), 0) pt,
                   coalesce(sum((s.metadata->'additional_usage_values'->'prompt_tokens_details'->>'cached_tokens')::bigint), 0) ch
                 from "LiteLLM_SpendLogs" s
                 where s.model_group = %(m)s and s.status = 'success'
                   and s."startTime" > (now() at time zone 'UTC') - make_interval(mins => %(n)s)""", {"m": model, "n": minutes})
    return rows[0] if rows else None


_names = {}  # ip -> (time, host name)
_dns = ThreadPoolExecutor(2, thread_name_prefix="dns")


def _resolve(ip):
    try:
        name = socket.gethostbyaddr(ip)[0].split(".")[0]
    except OSError:
        name = None
    _names[ip] = (time.time(), name)


def host_name(ip):
    """Host name (reverse DNS). Resolved in the background without blocking the page: may return None the first time."""
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        return None
    t, name = _names.get(ip, (0, None))
    if time.time() - t > 3600:
        if len(_names) > 500:
            _names.clear()
        _names[ip] = (time.time(), name)
        _dns.submit(_resolve, ip)
    return name


def _ip_owners(ips):
    """The person who used the computer with a valid key in the last 7 days; no guess if more than one person used it."""
    rows = _q("""select s.requester_ip_address ip, min(s.metadata->>'user_api_key_user_id') u
                 from "LiteLLM_SpendLogs" s
                 where s.requester_ip_address = any(%(ips)s) and s.status = 'success'
                   and s."startTime" > (now() at time zone 'UTC') - interval '7 days'
                   and s.api_key <> %(web)s and s.metadata->>'user_api_key_user_id' in
                     (select user_id from "LiteLLM_UserTable" where user_id <> 'default_user_id')
                 group by 1 having count(distinct s.metadata->>'user_api_key_user_id') = 1""",
              {"ips": ips, "web": web_key_hash()}) if ips else []
    return {r["ip"]: r["u"] for r in rows}


def recent_requests(n=8, model=None):
    rows = _q("""select s."startTime" t, s.metadata->>'user_api_key_alias' alias, s.metadata->>'user_agent' ua,
                   """ + PERSON + """ p, s.prompt_tokens pin, s.completion_tokens pout, s.request_duration_ms ms, s.status, s.model_group model,
                   s.requester_ip_address ip, """ + ERRMSG + """ err
                 from "LiteLLM_SpendLogs" s where true""" + MF + """ order by s."startTime" desc limit %(n)s""", {"mf": model, "web": web_key_hash(), "n": n})
    em = emails()
    owners = _ip_owners(sorted({r["ip"] for r in rows if r["p"] == "anon" and r["ip"]}))
    out = []
    for r in rows:
        tool, _ = logic.classify_tool(r["ua"], r["alias"], settings.web_key_alias)
        extra = {}
        if r["status"] != "success":
            uid = logic.key_is_user_id(r["err"], em) if r["p"] == "anon" else None
            extra = {"reason": "Anahtar yerine kullanıcı kimliği girilmiş" if uid else logic.error_reason(r["err"])}
            if r["p"] == "anon" and r["ip"]:
                guess = uid or owners.get(r["ip"])
                extra.update(ip=r["ip"], host=host_name(r["ip"]), guess=em.get(guess) if guess else None)
        out.append({"t": r["t"].replace(tzinfo=dt.timezone.utc).isoformat(), "name": person_label(r["p"], em), "tool": tool, "model": r["model"] or "",
                    "pin": r["pin"], "pout": r["pout"], "ms": r["ms"], "status": r["status"],
                    "limited": logic.is_limit_error(r["err"]), "err": (r["err"] or "")[:160], **extra})
    return out


def by_model(period):
    """Usage per model. Records with an empty name (requests rejected at authentication) are not counted."""
    start, end, _ = _range(period)
    web = web_key_hash()
    rows = _with_person(_q("""select s.model_group m, """ + KEY_EU + """, count(*) n, coalesce(sum(prompt_tokens),0) pin,
                   coalesce(sum(completion_tokens),0) pout, count(*) filter (where s.status='failure') fail
                 from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s and s."startTime" < %(b)s and coalesce(s.model_group,'') <> ''
                 group by 1,2,3""", {"web": web, "a": start, "b": end}), web)
    ids = real_user_ids()
    out, seen = {}, set()
    for r in rows:
        x = out.setdefault(r["m"], {"name": r["m"], "requests": 0, "pin": 0, "pout": 0, "fail": 0, "people": 0})
        x["requests"] += r["n"]
        x["pin"] += int(r["pin"])
        x["pout"] += int(r["pout"])
        x["fail"] += r["fail"]
        if (r["m"], r["p"]) not in seen and logic.is_real_person(r["p"], ids):
            seen.add((r["m"], r["p"]))
            x["people"] += 1
    # keep unknown names that used no tokens (misspelled models) out of the list
    return sorted((x for x in out.values() if x["pin"] + x["pout"] > 0), key=lambda x: -x["requests"])


def report(period):
    """Management report data."""
    s = summary(period)
    start, end, _ = _range(period)
    web = web_key_hash()
    weeks = _q("""select date_trunc('week', """ + LOCAL + """)::date w, count(*) n, coalesce(sum(total_tokens),0) tok
                  from "LiteLLM_SpendLogs" s where s."startTime" >= %(a)s - interval '35 days' and s."startTime" < %(b)s
                  group by 1 order by 1""", {"a": start, "b": end})
    # user agent is only in metadata: jsonb_to_record unpacks it once per request (each ->> would unpack it again)
    mix_rows = _q("""select x.user_agent ua, s.api_key k, count(*) n
                     from "LiteLLM_SpendLogs" s cross join lateral jsonb_to_record(s.metadata) x(user_agent text)
                     where s."startTime" >= %(a)s and s."startTime" < %(b)s group by 1,2""",
                  {"a": start, "b": end})
    own = _owners(sorted({r["k"] for r in mix_rows if r["k"]}))
    mix = {}
    for r in mix_rows:
        r["alias"] = own.get(r["k"], ("", ""))[1] or None
        _, cat = logic.classify_tool(r["ua"], r["alias"], settings.web_key_alias)
        mix[cat] = mix.get(cat, 0) + r["n"]
    total = sum(mix.values()) or 1
    mix_list = [{"cat": k, "label": logic.CATEGORY_LABELS[k], "pct": round(100 * v / total)} for k, v in
                sorted(mix.items(), key=lambda kv: -kv[1])]
    top = [p for p in per_person(period) if not p["system"]][:5]
    return {"summary": s, "weeks": [{"week": w["w"].isoformat(), "requests": w["n"], "tokens": w["tok"]} for w in weeks],
            "mix": mix_list, "top": top, "start": start.isoformat(), "end": end.isoformat()}


# --- Users, keys, invitations (read: SQL) ------------------------------------------
def users_and_keys():
    users = _q("""select user_id, user_email, user_role, models, created_at from "LiteLLM_UserTable"
                  where user_id <> 'default_user_id' order by created_at""")
    keys = _q("""select token, key_alias, user_id, spend, max_budget, budget_duration, budget_reset_at, max_parallel_requests,
                        rpm_limit, models, created_at, last_active, blocked, expires
                 from "LiteLLM_VerificationToken" where key_alias is not null order by created_at""")
    inv = _q("""select user_id, is_accepted, expires_at, created_at from "LiteLLM_InvitationLink" order by created_at desc""")
    last_use = {r["api_key"]: r["t"] for r in _q("""select api_key, max("startTime") t from "LiteLLM_SpendLogs" group by 1""")}
    by_user = {}
    for k in keys:
        k["last_used"] = last_use.get(k["token"]) or k["last_active"]
        k["mask"] = "…" + k["token"][-6:]
        by_user.setdefault(k["user_id"], []).append(k)
    invites = {}
    for i in inv:
        invites.setdefault(i["user_id"], i)
    out = []
    for u in users:
        ks = by_user.get(u["user_id"], [])
        i = invites.get(u["user_id"])
        out.append({"id": u["user_id"], "email": u["user_email"], "role": u["user_role"], "models": u["models"] or [],
                    "invite": {"accepted": i["is_accepted"], "expires": i["expires_at"].isoformat()} if i else None,
                    "keys": [_key_out(k) for k in ks]})
    service_keys = [_key_out(k) for k in by_user.get(None, [])]
    return {"users": out, "service_keys": service_keys}


def _key_out(k):
    iso = lambda d: d.replace(tzinfo=dt.timezone.utc).isoformat() if d else None
    tokens_m = k["max_budget"]
    return {"token": k["token"], "alias": k["key_alias"], "mask": k["mask"], "spend_m": round(k["spend"] or 0, 2),
            "budget_m": tokens_m, "budget_duration": k["budget_duration"], "reset": iso(k["budget_reset_at"]),
            "parallel": k["max_parallel_requests"], "rpm": k["rpm_limit"], "models": k["models"] or [],
            "created": iso(k["created_at"]), "last_used": iso(k["last_used"]), "blocked": bool(k["blocked"]),
            "expires": iso(k["expires"]),
            "quota_pct": round(100 * (k["spend"] or 0) / tokens_m) if tokens_m else None}


def pending_skills():
    """Skills Hub submissions waiting for an admin review (LiteLLM 1.111+; empty on older versions)."""
    try:
        rows = _q("""select s.id, s.plugin_name, s.operation, s.created_at, coalesce(u.user_email, s.submitted_by) as who
                     from "LiteLLM_SkillSubmission" s left join "LiteLLM_UserTable" u on u.user_id = s.submitted_by
                     where s.status = 'pending_review' order by s.created_at""")
    except psycopg.errors.UndefinedTable:
        return []
    return [{"type": "skill", "id": r["id"], "name": r["plugin_name"], "operation": r["operation"], "user": r["who"],
             "created": r["created_at"].replace(tzinfo=dt.timezone.utc).isoformat(),
             "url": settings.litellm_public_url.rstrip("/") + "/ui/"} for r in rows]


def skill_detail(submission_id):
    """A pending submission with its archive's file list and text contents, for review before approval."""
    rows = _q("""select s.id, s.plugin_name, s.operation, s.status, s.proposal_json, s.archive_content, s.scan_json,
                        s.created_at, coalesce(u.user_email, s.submitted_by) as who
                 from "LiteLLM_SkillSubmission" s left join "LiteLLM_UserTable" u on u.user_id = s.submitted_by
                 where s.id = %(id)s""", {"id": submission_id})
    if not rows:
        raise ValueError("Skill talebi bulunamadı")
    r = rows[0]
    try:
        manifest = json.loads(r["proposal_json"]).get("manifest", {})
    except (TypeError, ValueError):
        manifest = {}
    return {"id": r["id"], "name": r["plugin_name"], "operation": r["operation"], "status": r["status"],
            "user": r["who"], "created": r["created_at"].replace(tzinfo=dt.timezone.utc).isoformat(),
            "description": manifest.get("description") or "", "version": manifest.get("version") or "",
            "scan": r["scan_json"], "files": logic.archive_files(bytes(r["archive_content"] or b""))}


def _public_host():
    """LiteLLM writes download links of published skills from the request's Host header (unless PROXY_BASE_URL
    is set). Fulcrum reaches LiteLLM by its internal name, so pass the public host or the links point inside Docker."""
    return {"Host": httpx.URL(settings.litellm_public_url).netloc.decode()}


def skill_review(submission_id, approve, reason=None):
    if approve:
        return _api("PUT", f"/skill-hub/submissions/{submission_id}/approve", headers=_public_host())
    return _api("PUT", f"/skill-hub/submissions/{submission_id}/reject", json={"reason": reason} if reason else None,
                headers=_public_host())


def attention():
    data = users_and_keys()
    now = dt.datetime.now(dt.timezone.utc)
    items = []
    for u in data["users"]:
        for k in u["keys"]:
            if k["quota_pct"] is not None and k["quota_pct"] >= settings.quota_warn_pct and not k["blocked"]:
                items.append({"type": "quota", "pct": k["quota_pct"], "user": u["email"], "user_id": u["id"], "key": k["token"],
                              "alias": k["alias"], "spend_m": k["spend_m"], "budget_m": k["budget_m"], "reset": k["reset"]})
            ref = k["last_used"] or k["created"]
            if ref:
                age = (now - dt.datetime.fromisoformat(ref)).days
                if age >= settings.unused_key_days:
                    items.append({"type": "unused", "days": age, "user": u["email"], "user_id": u["id"], "key": k["token"],
                                  "alias": k["alias"], "never": k["last_used"] is None})
        inv = u["invite"]
        if inv and not inv["accepted"]:
            exp = dt.datetime.fromisoformat(inv["expires"]).replace(tzinfo=dt.timezone.utc)
            days_left = (exp - now).total_seconds() / 86400
            if days_left < 3:
                items.append({"type": "invite", "user": u["email"], "user_id": u["id"], "expired": days_left < 0,
                              "days_left": round(days_left, 1)})
    items += pending_skills()
    order = {"quota": 0, "invite": 1, "skill": 2, "unused": 3}
    items.sort(key=lambda i: (order[i["type"]], -(i.get("pct") or 0)))
    return items


# --- Management operations (LiteLLM API) -------------------------------------------
def _api(method, path, json=None, params=None, headers=None):
    r = httpx.request(method, settings.litellm_url + path, json=json, params=params, timeout=30,
                      headers={"Authorization": "Bearer " + settings.litellm_master_key, **(headers or {})})
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message") or r.text
        except Exception:
            msg = r.text
        raise RuntimeError("LiteLLM: " + str(msg)[:300])
    return r.json() if r.content else {}


INVITE_ROLES = ("internal_user", "internal_user_viewer")


def model_info():
    return _api("GET", "/model/info")


def invite(email, role="internal_user", models=None):
    if role not in INVITE_ROLES:
        raise ValueError("Geçersiz rol")
    u = _api("POST", "/user/new", {"user_email": email, "user_role": role, "models": models or [settings.public_model],
                                   "auto_create_key": False})
    return renew_invite(u["user_id"])


def renew_invite(user_id):
    i = _api("POST", "/invitation/new", {"user_id": user_id})
    return {"user_id": user_id, "link": settings.litellm_public_url.rstrip("/") + "/ui?invitation_id=" + i["id"],
            "expires": i.get("expires_at")}


def new_key(user_id, alias, parallel=2, rpm=30, budget_m=100, models=None):
    """budget_m None = unlimited. Since LiteLLM fills an empty budget with the default, an unlimited key is opened up after creation."""
    k = _api("POST", "/key/generate", {"user_id": user_id, "key_alias": alias, "models": models or [settings.public_model],
                                       "max_parallel_requests": parallel, "rpm_limit": rpm, "max_budget": budget_m,
                                       "budget_duration": "30d"})
    if budget_m is None:
        _api("POST", "/key/update", {"key": k["key"], "max_budget": None})
    return {"key": k["key"], "alias": alias}


def set_user_limits(user_id, parallel, rpm, budget_m):
    keys = [k for k in users_and_keys_for(user_id)]
    for t in keys:
        _api("POST", "/key/update", {"key": t, "max_parallel_requests": parallel, "rpm_limit": rpm, "max_budget": budget_m,
                                     "budget_duration": "30d"})
    return len(keys)


def users_and_keys_for(user_id):
    return [r["token"] for r in _q('select token from "LiteLLM_VerificationToken" where user_id=%(u)s and key_alias is not null',
                                   {"u": user_id})]


def set_user_models(user_id, models):
    """Models the person and all of their API keys may use."""
    _api("POST", "/user/update", {"user_id": user_id, "models": models})
    keys = users_and_keys_for(user_id)
    for t in keys:
        _api("POST", "/key/update", {"key": t, "models": models})
    return len(keys)


def set_key_budget(token, budget_m):
    _api("POST", "/key/update", {"key": token, "max_budget": budget_m, "budget_duration": "30d"})


def block_key(token, blocked=True):
    _api("POST", "/key/block" if blocked else "/key/unblock", {"key": token})


def delete_key(token):
    _api("POST", "/key/delete", {"keys": [token]})


def _not_admin(user_id):
    if user_id == "default_user_id" or _q("""select 1 from "LiteLLM_UserTable" where user_id = %(u)s and user_role like 'proxy_admin%%'""", {"u": user_id}):
        raise ValueError("Yönetici hesapları panelden değiştirilemez veya silinemez")


def set_role(user_id, role):
    if role not in ("internal_user", "internal_user_viewer"):
        raise ValueError("gecersiz rol")
    _not_admin(user_id)
    _api("POST", "/user/update", {"user_id": user_id, "user_role": role})


def delete_user(user_id):
    _not_admin(user_id)
    _api("POST", "/user/delete", {"user_ids": [user_id]})


def move_model_access(old, new):
    """After a model is renamed (new) or removed (new=None): replace it in the model lists of users, keys and teams.
    Session keys of the LiteLLM UI can't be updated through the API and expire on their own; they are counted as skipped."""
    def fixed(ms):
        out = []
        for m in ms or []:
            m = new if m == old else m
            if m and m not in out:
                out.append(m)
        return out
    done, skipped = 0, 0
    for table, col, path in (("LiteLLM_UserTable", "user_id", "/user/update"), ("LiteLLM_TeamTable", "team_id", "/team/update")):
        for r in _q('select %s, models from "%s" where %%(m)s = any(models)' % (col, table), {"m": old}):
            ms = fixed(r["models"])
            if not ms:  # empty = all models; never widen access
                skipped += 1
                continue
            _api("POST", path, {col: r[col], "models": ms})
            done += 1
    for r in _q('select token, models from "LiteLLM_VerificationToken" where %(m)s = any(models)', {"m": old}):
        ms = fixed(r["models"])
        if not ms:  # an empty list would mean "all models": leave the key alone, it simply can't use the removed model
            skipped += 1
            continue
        try:
            _api("POST", "/key/update", {"key": r["token"], "models": ms})
            done += 1
        except RuntimeError:
            skipped += 1
    return done, skipped


def try_model(name, kind):
    """A small request to a model through LiteLLM. kind: chat | tools | messages. Returns None when it works, else the error."""
    h = {"Authorization": "Bearer " + settings.litellm_master_key}
    if kind == "messages":
        path, body = "/v1/messages", {"model": name, "max_tokens": 4096, "thinking": {"type": "enabled", "budget_tokens": 2048},
                                      "messages": [{"role": "user", "content": "2+2? Answer with the number only."}]}
        h["anthropic-version"] = "2023-06-01"
    else:
        body = {"model": name, "max_tokens": 4096, "messages": [{"role": "user", "content": "Reply with only the word OK."}]}
        if kind == "tools":
            body["messages"] = [{"role": "user", "content": "What is the weather in Paris? Use the tool."}]
            body["tools"] = [{"type": "function", "function": {"name": "get_weather", "description": "Current weather of a city",
                              "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]
        path = "/v1/chat/completions"
    try:
        r = httpx.post(settings.litellm_url + path, json=body, headers=h, timeout=300)
    except httpx.HTTPError as e:
        return type(e).__name__
    if r.status_code >= 400:
        try:
            return str(r.json().get("error", {}).get("message") or r.text)[:300]
        except Exception:
            return r.text[:300]
    d = r.json()
    if kind == "messages":
        return None if any(b.get("type") == "text" and b.get("text") for b in d.get("content") or []) else "boş cevap"
    msg = (d.get("choices") or [{}])[0].get("message") or {}
    if kind == "tools":
        return None if msg.get("tool_calls") else "araç çağrısı gelmedi"
    return None if (msg.get("content") or msg.get("reasoning_content")) else "boş cevap"


def alive(timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if httpx.get(settings.litellm_url + "/health/liveliness", timeout=3).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(3)
    return False
