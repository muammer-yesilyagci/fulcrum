import datetime as dt
import json

import pytest

from app import logic

COMPOSE = """services:
  ollama:
    environment:
      - OLLAMA_KEEP_ALIVE=-1          # keep the model loaded on the GPU
      - OLLAMA_NUM_PARALLEL=6
      - OLLAMA_CONTEXT_LENGTH=212992
      - OLLAMA_FLASH_ATTENTION=1
"""

LITELLM = """model_list:
  - model_name: other
    model_info:
      max_input_tokens: 1000
  - model_name: inkling-2-mini
    litellm_params:
      model: openai/my-model
    model_info:
      max_input_tokens: 212992
      max_output_tokens: 32768
"""


def test_models_parsing_and_validation():
    d = {"data": [
        {"model_name": "q", "litellm_params": {"model": "hosted_vllm/x", "api_base": "http://h:8001/v1"}, "model_info": {"max_input_tokens": 5}},
        {"model_name": "i", "litellm_params": {"model": "openai/i", "api_base": "http://ollama/v1"}},
        {"model_name": "q", "litellm_params": {}}]}
    ms = logic.parse_model_info(d, "i")
    assert [m["name"] for m in ms] == ["i", "q"] and ms[0]["local"] and not ms[1]["local"] and ms[1]["ctx"] == 5
    assert logic.check_models(None, ["i", "q"]) == ["i", "q"]
    assert logic.check_models(["q"], ["i", "q"]) == ["q"]
    for bad in ([], ["z"], "q"):
        with pytest.raises(ValueError):
            logic.check_models(bad, ["i", "q"])


def test_engine_metrics():
    sg = """# HELP sglang:num_running_reqs x
sglang:num_running_reqs{a="1"} 2.0
sglang:num_queue_reqs{a="1"} 3.0
sglang:num_queue_reqs_other{a="1"} 9.0
sglang:full_token_usage{a="1"} 0.25
sglang:realtime_tokens_total{mode="prefill_compute"} 1000.0
sglang:realtime_tokens_total{mode="decode"} 50.0
sglang:realtime_tokens_total{mode="prefill_cache"} 3000.0
sglang:time_to_first_token_seconds_sum{s="true"} 4.0
sglang:time_to_first_token_seconds_sum{s="false"} 2.0
sglang:time_to_first_token_seconds_count{s="true"} 3.0
"""
    m = logic.parse_engine_metrics(sg)
    assert m == {"engine": "SGLang", "running": 2, "queue": 3, "kv": 0.25, "dec": 50, "pre": 1000, "hit": 3000, "ttft_s": 6, "ttft_n": 3}
    v = logic.parse_engine_metrics("vllm:num_requests_running 1\nvllm:num_requests_waiting 4\nvllm:generation_tokens_total 7\n")
    assert (v["engine"], v["running"], v["queue"], v["dec"], v["hit"]) == ("vLLM", 1, 4, 7, None)
    assert logic.parse_engine_metrics("foo 1") is None


def test_engine_rates():
    c = lambda d, p, h, s, n: {"dec": d, "pre": p, "hit": h, "ttft_s": s, "ttft_n": n}
    hist = [(0, c(0, 0, 0, 0, 0)), (590, c(1000, 2000, 6000, 10, 4)), (600, c(2000, 4000, 6000, 15, 5))]
    r = logic.engine_rates(hist, 600)
    assert r == {"tok_s": 100.0, "read_s": 200.0, "ttft": 3.0, "hit_pct": 60.0}
    assert logic.engine_rates(hist[:1], 0)["tok_s"] is None
    # no requests: rate 0, time unknown
    z = logic.engine_rates([(0, c(5, 5, 5, 1, 1)), (5, c(5, 5, 5, 1, 1))], 5)
    assert z == {"tok_s": 0.0, "read_s": 0.0, "ttft": None, "hit_pct": None}
    # a reset counter must not produce a negative rate
    assert logic.engine_rates([(0, c(99, 9, 9, 9, 9)), (5, c(1, 1, 1, 1, 1))], 5)["tok_s"] is None


def test_model_prices():
    m = logic.parse_price_map("q=~qwen/q-flash, r=qwen/r,bozuk", "i", "tm/i")
    assert m == {"i": ("tm/i", False), "q": ("qwen/q-flash", True), "r": ("qwen/r", False)}
    assert logic.model_cost(2_000_000, 1_000_000, {"in": 0.5, "out": 3}) == 4.0
    assert logic.model_cost(1, 1, None) is None and logic.model_cost(1, 1, {"in": None}) is None


def test_estimate_matches_measurement():
    e = logic.estimate_vram(6, 212992)
    assert 44.7 <= e["used_gb"] <= 45.6  # measured 44.7 GiB (45819 MiB); estimate slightly conservative
    assert e["verdict"] == "fits"


def test_estimate_verdicts():
    assert logic.estimate_vram(6, 327680)["verdict"] == "no"
    assert logic.estimate_vram(12, 65536)["verdict"] == "fits"
    tight = [s for s in range(1, 13) for c in (196608, 212992, 229376) if logic.estimate_vram(s, c)["verdict"] == "tight"]
    assert tight  # at least one case sits at the limit


def test_compose_env_roundtrip():
    t = logic.set_compose_env(COMPOSE, "OLLAMA_NUM_PARALLEL", 4)
    t = logic.set_compose_env(t, "OLLAMA_CONTEXT_LENGTH", 262144)
    assert logic.get_compose_env(t, "OLLAMA_NUM_PARALLEL") == "4"
    assert logic.get_compose_env(t, "OLLAMA_CONTEXT_LENGTH") == "262144"
    assert "# keep the model loaded on the GPU" in t
    assert logic.get_compose_env(t, "OLLAMA_FLASH_ATTENTION") == "1"
    with pytest.raises(ValueError):
        logic.set_compose_env(COMPOSE, "NOPE", 1)


def test_litellm_max_input_only_target_model():
    t = logic.set_litellm_max_input(LITELLM, "inkling-2-mini", 131072)
    assert "max_input_tokens: 131072" in t
    assert "max_input_tokens: 1000" in t
    with pytest.raises(ValueError):
        logic.set_litellm_max_input(LITELLM, "missing", 1)


SLOTS = [
    {"id": 0, "n_ctx": 212992, "is_processing": False, "id_task": 1, "n_prompt_tokens": 10, "n_prompt_tokens_processed": 0,
     "params": {"n_predict": 2500}, "next_token": [{"n_decoded": 0}]},
    {"id": 1, "n_ctx": 212992, "is_processing": True, "id_task": 7, "n_prompt_tokens": 1000, "n_prompt_tokens_processed": 620,
     "params": {"n_predict": -1}, "next_token": [{"n_decoded": 0}]},
    {"id": 2, "n_ctx": 212992, "is_processing": True, "id_task": 9, "n_prompt_tokens": 500, "n_prompt_tokens_processed": 500,
     "params": {}, "next_token": [{"n_decoded": 812}]},
]


def test_parse_slots_phases():
    raw = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n" + json.dumps(SLOTS)
    s = logic.parse_slots(logic.http_body(raw.encode()))
    assert [x["phase"] for x in s] == ["idle", "reading", "generating"]
    assert s[1]["read_pct"] == 62
    assert s[2]["decoded"] == 812


def test_port_from_args():
    assert logic.port_from_args("/usr/lib/ollama/llama-server --model x --port 46855 --host 127.0.0.1") == 46855
    assert logic.port_from_args("ollama serve") is None


def test_count_established():
    text = """  sl  local_address rem_address   st
   0: 00000000:2CAA 00000000:0000 0A 00000000:00000000
   1: 0100007F:2CAA 0100007F:D2F0 01 00000000:00000000
   2: 0100007F:B6F7 0100007F:2CAA 01 00000000:00000000
   3: 0200007F:2CAA 0100007F:D2F1 06 00000000:00000000
"""
    assert logic.count_established(text, 11434) == 1  # only ESTABLISHED with local port 11434


@pytest.mark.parametrize("ua,alias,expected", [
    ("claude-cli/2.1.101 (external, cli)", "a-claude", ("Claude Code", "code")),
    ("Codex Desktop/0.171.0", "x", ("Codex", "code")),
    ("Python-urllib/3.14", "open-webui", ("Web sohbet", "web")),
    ("Python/3.12 aiohttp/3.14.5", "n8n-key", ("Python", "auto")),
    ("Mozilla/5.0 (Windows NT 10.0)", None, ("Tarayıcı", "other")),
    (None, None, ("Diğer", "other")),
])
def test_classify_tool(ua, alias, expected):
    assert logic.classify_tool(ua, alias) == expected


def test_limit_error():
    assert logic.is_limit_error("Max parallel request limit reached")
    assert logic.is_limit_error("Budget has been exceeded!")
    assert not logic.is_limit_error("prompt is longer than the context length")


def _slot(i, task, busy=True, decoded=0):
    return {"id": i, "task": task, "busy": busy, "decoded": decoded, "n_prompt": 100}


def test_stuck_tracker_time_and_tokens_and_dismiss():
    t = logic.StuckTracker(minutes=10, tokens=16000)
    assert t.update([_slot(0, 1)], 1000) == []
    alerts = t.update([_slot(0, 1)], 1000 + 601)
    assert len(alerts) == 1 and alerts[0]["reasons"] == ["long"]
    t.dismiss(0, 1)
    assert t.update([_slot(0, 1)], 2000) == []
    # new task -> counter resets; many tokens -> warning
    assert t.update([_slot(0, 2, decoded=20000)], 2001)[0]["reasons"] == ["tokens"]
    # idle slot -> tracking cleared
    assert t.update([_slot(0, 2, busy=False)], 2002) == []
    assert 0 not in t.started


def test_password_hash():
    h = logic.hash_password("Gizli-Parola-1")
    assert logic.verify_password("Gizli-Parola-1", h)
    assert not logic.verify_password("yanlis", h)
    assert not logic.verify_password("x", "bozuk")


def test_is_real_person():
    ids = {"u1"}
    assert logic.is_real_person("u1", ids)
    assert logic.is_real_person("web:a@b.io", ids)
    for p in ["web:", "anon", "default_user_id", "alias:test-dev", "deleted-user", "", None]:
        assert not logic.is_real_person(p, ids)


def test_parse_openrouter_price():
    data = {"data": [{"id": "x/other", "pricing": {"prompt": "0.000001"}},
                     {"id": "thinkingmachines/inkling-2-mini", "name": "Inkling 2 Mini",
                      "pricing": {"prompt": "0.00000006", "completion": "0.00000024"}}]}
    p = logic.parse_openrouter_price(data, "thinkingmachines/inkling-2-mini")
    assert p == {"in": 0.06, "out": 0.24, "model": "thinkingmachines/inkling-2-mini", "name": "Inkling 2 Mini"}
    assert logic.parse_openrouter_price(data, "yok/model") is None
    assert logic.parse_openrouter_price({}, "a") is None


def test_queue_length():
    assert logic.queue_length(3, 1, 6) == 0      # free slot exists: keep-alive connections don't count as queue
    assert logic.queue_length(0, 0, 6) == 0
    assert logic.queue_length(8, 6, 6) == 2      # all slots busy: the excess is queued
    assert logic.queue_length(6, 6, 6) == 0
    assert logic.queue_length(2, 0, 0) == 0      # no slot info


def test_autoloader():
    a = logic.AutoLoader()
    assert not a.should_load(["my-model:latest"], "my-model", False, 0)
    assert not a.should_load([], "my-model", False, 0)       # first check: wait
    assert a.should_load([], "my-model", False, 10)          # second: load
    a.done(False, 10)
    assert not a.should_load([], "my-model", False, 20)
    assert not a.should_load([], "my-model", False, 69)      # 60 s wait
    assert a.should_load([], "my-model", False, 70)
    a.done(False, 70)
    a.should_load([], "my-model", False, 80)
    assert not a.should_load([], "my-model", False, 180)     # wait is now 120 s
    assert a.should_load([], "my-model", False, 190)
    a.done(True, 190)
    assert (a.fails, a.next_try) == (0, 0)
    assert not a.should_load([], "my-model", True, 200)      # settings being applied: stay out
    assert not a.should_load([], "my-model", False, 210)
    assert a.should_load(["other:latest"], "my-model", False, 220)


@pytest.mark.parametrize("msg,want", [
    ("Authentication Error, No api key passed in.", "Anahtar gönderilmemiş"),
    ("401: LiteLLM Virtual Key expected. Received=ab12****cd34, expected to start with 'sk-'.", "Yanlış anahtar: sk- ile başlamıyor"),
    ("Authentication Error, Invalid API key provided.", "Anahtar bulunamadı (yanlış veya silinmiş)"),
    ("Authentication Error, Key is blocked. Update via `/key/unblock` if you're an admin.", "Anahtar engelli"),
    ("Budget has been exceeded! Key=x Current cost: 20.1, Max budget: 20.0", "Aylık token kotası doldu"),
    ("litellm.RateLimitError: Rate limit exceeded for X Limit type: max_parallel_requests. Current limit: 2", "Aynı anda istek sınırı"),
    ("litellm.RateLimitError: Rate limit exceeded for X Limit type: requests. Current limit: 5", "Dakikada istek sınırı"),
    ("The requested model 'x' is not available for this API key, or the model name is invalid.", "Model bu anahtara açık değil"),
    ("litellm.ContextWindowExceededError: request (215229 tokens) exceeds the available context size", "Girdi çok uzun (bağlam sınırı)"),
    ("baska bir sey", ""), (None, ""),
])
def test_error_reason(msg, want):
    assert logic.error_reason(msg) == want


def test_key_is_user_id():
    a, b = "f3e40000-0000-0000-0000-00000000f55b", "f3e41111-0000-0000-0000-00000000f55b"
    msg = "401: LiteLLM Virtual Key expected. Received=f3e4****f55b, expected to start with 'sk-'."
    assert logic.key_is_user_id(msg, {a: "x", "default_user_id": "y"}) == a
    assert logic.key_is_user_id(msg, [a, b]) is None  # ambiguous
    assert logic.key_is_user_id(msg.replace("f3e4****f55b", "****"), [a]) is None
    assert logic.key_is_user_id(None, [a]) is None


def test_parse_budget():
    assert logic.parse_budget(None) is None and logic.parse_budget("") is None and logic.parse_budget("unlimited") is None
    assert logic.parse_budget(250) == 250.0 and logic.parse_budget("50") == 50.0
    for bad in (0, -1, 10001, "x"):
        with pytest.raises(ValueError):
            logic.parse_budget(bad)


def test_engine_metrics_ninfer():
    t = """# HELP ninfer_requests_running x
ninfer_max_concurrency 3
ninfer_requests_running 2
ninfer_requests_waiting 1
ninfer_requests_paused 1
ninfer_device_kv_used_pages 3072
ninfer_device_kv_capacity_pages 12288
ninfer_generation_tokens_total 377
ninfer_prefill_tokens_total 1037
ninfer_prompt_tokens_cached_total 366
ninfer_time_to_first_token_seconds_sum 3.5
ninfer_time_to_first_token_seconds_count 12
ninfer_time_to_first_token_seconds_bucket{le="+Inf"} 12
"""
    m = logic.parse_engine_metrics(t)
    assert m == {"engine": "NInfer", "running": 2, "queue": 2, "kv": 0.25, "max": 3, "dec": 377, "pre": 1037, "hit": 366,
                 "ttft_s": 3.5, "ttft_n": 12}


def test_key_envs_and_env():
    cfg = """model_list:
  - model_name: a
    litellm_params:
      api_base: http://ollama:11434/v1
      api_key: ollama
  - model_name: b   # comment
    litellm_params:
      model: hosted_vllm/x
      api_base: http://10.0.0.1:8100/v1/
      api_key: os.environ/B_KEY
  - model_name: c
    litellm_params:
      api_key: "os.environ/C_KEY"
      api_base: "http://10.0.0.2:9/v1"
general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
"""
    assert logic.key_envs(cfg) == {"http://10.0.0.1:8100/v1": "B_KEY", "http://10.0.0.2:9/v1": "C_KEY"}
    assert logic.parse_env("# x\nA=1\n\nB='iki'\nC=\nbozuk\n") == {"A": "1", "B": "iki", "C": ""}


def _zip(files):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


def test_archive_files_lists_skill_first_and_reads_text():
    out = logic.archive_files(_zip({"a/references/x.md": "ref", "a/SKILL.md": "# Skill", "a/run.sh": "echo hi",
                                    "a/logo.png": b"\x89PNG"}))
    assert out[0]["name"] == "a/SKILL.md" and out[0]["text"] == "# Skill"
    by = {f["name"]: f for f in out}
    assert by["a/run.sh"]["text"] == "echo hi"
    assert by["a/logo.png"]["text"] is None and by["a/logo.png"]["note"] == "binary"


def test_archive_files_caps_size_and_handles_bad_input():
    out = logic.archive_files(_zip({"big.md": "x" * 300}), max_file=100)
    assert out[0]["note"] == "large" and out[0]["text"] is None
    assert logic.archive_files(b"not a zip")[0]["note"] == "bad"
    assert logic.archive_files(b"") == []


def test_llama_slots():
    def sl(i, task, busy, dec, pre):
        return {"id": i, "id_task": task, "is_processing": busy, "n_ctx": 10000, "n_prompt_tokens": 2 * pre,
                "n_prompt_tokens_processed": pre, "next_token": [{"n_decoded": dec}]}
    st, state, d = logic.llama_slots([sl(0, 5, True, 40, 1000), sl(1, 3, False, 0, 0)], None)
    assert st == {"engine": "llama.cpp", "running": 1, "queue": 0, "kv": 0.204, "max": 2} and d == (0, 0)
    # same task continues -> difference; slot 1 got a new task -> counted from zero
    st, state, d = logic.llama_slots([sl(0, 5, True, 90, 1000), sl(1, 7, True, 10, 500)], state)
    assert st["running"] == 2 and d == (60, 500) and st["kv"] == 0.31
    assert logic.llama_slots([], state)[0]["max"] is None and logic.llama_slots([], state)[0]["kv"] is None
    # an idle server holds nothing; usage is capped at 100%
    assert logic.llama_slots([sl(0, 5, False, 0, 0)], None)[0]["kv"] == 0
    assert logic.llama_slots([sl(0, 5, True, 9000, 9000)], None)[0]["kv"] == 1.0


def test_log_latency_cache():
    assert logic.log_latency_cache({"n": 4, "ttft": 6.0, "pt": 1000, "ch": 950}) == {"ttft": 1.5, "hit_pct": 95.0}
    assert logic.log_latency_cache({"n": 0, "ttft": None, "pt": 0, "ch": 0}) == {"ttft": None, "hit_pct": None}
    assert logic.log_latency_cache(None) == {"ttft": None, "hit_pct": None}


def test_person_of_matches_sql_person():
    assert logic.person_of(True, "a@x", "u1", "web-key") == "web:a@x"
    assert logic.person_of(True, None, "", "") == "web:"
    assert logic.person_of(False, "", "u1", "laptop") == "u1"
    assert logic.person_of(False, "", "", "ci-bot") == "alias:ci-bot"
    assert logic.person_of(False, "", "", "") == "anon"


def test_merge_people_sums_per_person():
    t1, t2 = dt.datetime(2026, 12, 1), dt.datetime(2026, 12, 2)
    rows = logic.merge_people([
        {"p": "u1", "n": 3, "pin": 10, "pout": 5, "fail": 1, "limited": 0, "last": t1, "alias": "laptop"},
        {"p": "u2", "n": 5, "pin": 1, "pout": 1, "fail": 0, "limited": 0, "last": t1, "alias": ""},
        {"p": "u1", "n": 4, "pin": 20, "pout": 5, "fail": 0, "limited": 1, "last": t2, "alias": "agent"},
    ])
    assert [r["p"] for r in rows] == ["u1", "u2"]
    assert rows[0] == {"p": "u1", "n": 7, "pin": 30, "pout": 10, "fail": 1, "limited": 1, "last": t2, "aliases": "agent,laptop"}
    assert rows[1]["aliases"] == ""
