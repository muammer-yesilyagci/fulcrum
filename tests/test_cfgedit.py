import pytest

from app import cfgedit as c

CFG = """model_list:
  - model_name: local-model
    litellm_params:
      model: openai/llama3
      api_base: http://ollama:11434/v1
      api_key: ollama
    model_info:
      input_cost_per_token: 0.000001
      max_input_tokens: 32768

  # team model on another machine
  # second note line
  - model_name: remote-a
    litellm_params:
      model: hosted_vllm/old-id
      api_base: http://10.0.0.5:8100/v1
      api_key: os.environ/REMOTE_A_KEY   # rotated by hand
      max_parallel_requests: 3
    model_info:
      max_input_tokens: 262144
      supports_vision: true

# settings below
litellm_settings:
  default_key_generate_params:
    models: ["local-model", "remote-a"]
"""


def test_blocks_and_comments():
    bs = c.blocks(CFG)
    assert [b["name"] for b in bs] == ["local-model", "remote-a"]
    a = bs[1]
    lines = CFG.split("\n")
    assert lines[a["head"]] == "  # team model on another machine"
    assert lines[a["end"] - 1] == "      supports_vision: true"
    assert a["params"]["api_key"] == "os.environ/REMOTE_A_KEY" and c.env_of(a) == "REMOTE_A_KEY"
    assert a["info"]["max_input_tokens"] == "262144"
    assert bs[0]["end"] < a["head"]


def test_upsert_existing_keeps_other_lines():
    t = c.upsert(CFG, "remote-a", {"model": "hosted_vllm/new-id", "max_parallel_requests": 8, "additional_drop_params": ["reasoning_effort"]},
                 {"max_input_tokens": 786432, "supports_function_calling": True}, new_name="remote-b")
    b = c.find(t, "remote-b")
    assert c.find(t, "remote-a") is None
    assert b["params"]["model"] == "hosted_vllm/new-id" and b["params"]["max_parallel_requests"] == "8"
    assert b["params"]["additional_drop_params"] == '["reasoning_effort"]'
    assert b["info"] == {"max_input_tokens": "786432", "supports_vision": "true", "supports_function_calling": "true"}
    assert "  # team model on another machine" in t and "# settings below" in t
    assert c.find(t, "local-model") == c.find(CFG, "local-model")


def test_upsert_new_and_remove_roundtrip():
    t = c.upsert(CFG, "new-one", {"model": "hosted_vllm/x", "api_base": "http://h:1/v1", "api_key": "os.environ/MODEL_NEW_ONE_API_KEY"},
                 {"max_input_tokens": 4096}, comment="added by Fulcrum")
    b = c.find(t, "new-one")
    assert b["params"]["api_base"] == "http://h:1/v1" and b["info"]["max_input_tokens"] == "4096"
    assert t.split("\n")[b["head"]] == "  # added by Fulcrum"
    assert t.index("new-one") < t.index("litellm_settings:")
    assert c.remove(t, "new-one") == CFG


def test_remove_takes_its_comments():
    t = c.remove(CFG, "remote-a")
    assert "team model" not in t and "remote-a\"" in t and "# settings below" in t
    assert [b["name"] for b in c.blocks(t)] == ["local-model"]


def test_rename_in_lists():
    assert 'models: ["local-model", "remote-b"]' in c.rename_in_lists(CFG, "remote-a", "remote-b")
    assert 'models: ["local-model"]' in c.rename_in_lists(CFG, "remote-a", None)


def test_env_and_compose():
    env = "A=1\n# c\nREMOTE_A_KEY=old\n"
    assert c.set_env(env, "REMOTE_A_KEY", "new") == "A=1\n# c\nREMOTE_A_KEY=new\n"
    assert c.set_env(env, "B_KEY", "x") == "A=1\n# c\nREMOTE_A_KEY=old\nB_KEY=x\n"
    assert c.env_var_for("my-model.v2") == "MODEL_MY_MODEL_V2_API_KEY"
    assert c.env_var_for("m", {"MODEL_M_API_KEY"}) == "MODEL_M_2_API_KEY"
    comp = """services:
  litellm:
    image: x
    environment:
      - A=${A}   # note
      - B=1

  other:
    environment:
      - C=1
"""
    t, ch = c.compose_pass_env(comp, "litellm", "NEW_KEY")
    assert ch and "      - B=1\n      - NEW_KEY=${NEW_KEY}   # added by Fulcrum\n\n  other:" in t
    assert c.compose_pass_env(t, "litellm", "NEW_KEY") == (t, False)
    with pytest.raises(ValueError):
        c.compose_pass_env(comp, "missing", "X")


def test_checks():
    with pytest.raises(ValueError):
        c.check_key("abc def")
    with pytest.raises(ValueError):
        c.check_key("a$b")
    assert c.check_key(" abc123 ") == "abc123"
    assert c.check_base("http://10.0.0.5:8100/v1/") == "http://10.0.0.5:8100/v1"
    with pytest.raises(ValueError):
        c.check_base("file:///etc/passwd")
    with pytest.raises(ValueError):
        c.check_name("bad name")
