"""Line-based edits of LiteLLM config.yaml, the compose file and .env (pure functions, no I/O).

No YAML library on purpose: a round trip through one would drop the comments people keep in these files.
Only the parts Fulcrum manages are touched; every other line stays byte for byte the same."""
import json
import re

ITEM = re.compile(r"^(\s*)-\s*model_name:\s*(\S+?)\s*(#.*)?$")
TOP = re.compile(r"^[A-Za-z_][\w-]*\s*:")
SAFE = re.compile(r"^[A-Za-z0-9._/:@+-]+$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}$")
ENV = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


def check_name(v, what="ad"):
    v = (v or "").strip()
    if not NAME.match(v):
        raise ValueError("Geçersiz " + what + ": " + v[:40])
    return v


def check_key(v):
    """API key typed into the panel. It ends up in .env, so characters that compose would interpret are refused."""
    v = (v or "").strip()
    if not v or len(v) > 512 or re.search(r"[\s'\"$#`\\]", v):
        raise ValueError("Anahtar boş ya da geçersiz karakter içeriyor")
    return v


def check_base(v):
    v = (v or "").strip().rstrip("/")
    if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+(/[A-Za-z0-9._~/-]*)?$", v):
        raise ValueError("Geçersiz adres: " + v[:80])
    return v


def scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return json.dumps(list(v))
    s = str(v)
    return s if SAFE.match(s) else json.dumps(s)


def _unquote(v):
    v = v.split(" #", 1)[0].strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    return v


def blocks(text):
    """Models in model_list: [{name, start, end, head, indent, params{}, info{}}].
    start..end are line indexes of the item (end exclusive); head is where its leading comment lines begin."""
    lines = text.split("\n")
    out, in_list, cur = [], False, None
    for i, line in enumerate(lines):
        if TOP.match(line):
            if cur:
                cur["end"] = i
                cur = None
            in_list = line.split(":", 1)[0].strip() == "model_list"
            continue
        if not in_list:
            continue
        m = ITEM.match(line)
        if m:
            # comment lines right above an item belong to it, not to the previous one
            head = i
            while head > 0 and lines[head - 1].strip().startswith("#") and (not cur or head - 1 > cur["start"]):
                head -= 1
            if cur:
                cur["end"] = head
            cur = {"name": m.group(2).strip("'\""), "start": i, "end": len(lines), "head": head, "indent": len(m.group(1)),
                   "params": {}, "info": {}}
            out.append(cur)
    for b in out:
        # trailing blank lines (and comments that introduce the next top-level section) are not part of the item
        e = b["end"]
        while e > b["start"] + 1 and (not lines[e - 1].strip() or lines[e - 1].startswith("#")):
            e -= 1
        b["end"] = e
        sec = None
        for line in lines[b["start"] + 1:b["end"]]:
            s = line.split("#", 1)[0].rstrip()
            if not s.strip():
                continue
            ind = len(s) - len(s.lstrip())
            key, _, val = s.strip().partition(":")
            if ind <= b["indent"] + 2 and not val.strip():
                sec = {"litellm_params": "params", "model_info": "info"}.get(key)
            elif sec and val.strip():
                b[sec][key] = _unquote(val)
    return out


def find(text, name):
    return next((b for b in blocks(text) if b["name"] == name), None)


def env_of(block):
    k = (block or {}).get("params", {}).get("api_key", "")
    return k.split("os.environ/", 1)[1] if k.startswith("os.environ/") else None


def _set_in_section(lines, start, end, indent, section, key, value):
    """Sets section.key inside lines[start:end]; adds the section or key if missing. Returns the new end."""
    sec_ind = indent + 2
    val_ind = None
    s_line = None
    for i in range(start + 1, end):
        st = lines[i].split("#", 1)[0].rstrip()
        if not st.strip():
            continue
        ind = len(st) - len(st.lstrip())
        if ind == sec_ind and st.strip() == section + ":":
            s_line = i
            continue
        if s_line is not None and ind <= sec_ind:
            break
        if s_line is not None and i > s_line:
            if val_ind is None:
                val_ind = ind
            if ind == val_ind and st.strip().split(":", 1)[0] == key:
                lines[i] = " " * ind + key + ": " + scalar(value)
                return end
    if s_line is None:
        # new section at the end of the item
        ins = end
        while ins > start + 1 and not lines[ins - 1].strip():
            ins -= 1
        lines[ins:ins] = [" " * sec_ind + section + ":", " " * (sec_ind + 2) + key + ": " + scalar(value)]
        return end + 2
    # last line of the section
    last = s_line
    for i in range(s_line + 1, end):
        st = lines[i].split("#", 1)[0].rstrip()
        if not st.strip():
            continue
        if len(st) - len(st.lstrip()) <= sec_ind:
            break
        last = i
    lines.insert(last + 1, " " * (val_ind or sec_ind + 2) + key + ": " + scalar(value))
    return end + 1


def _remove_in_section(lines, start, end, indent, section, key):
    sec_ind, in_sec = indent + 2, False
    for i in range(start + 1, end):
        st = lines[i].split("#", 1)[0].rstrip()
        if not st.strip():
            continue
        ind = len(st) - len(st.lstrip())
        if ind == sec_ind:
            in_sec = st.strip() == section + ":"
            continue
        if in_sec and st.strip().split(":", 1)[0] == key:
            del lines[i]
            return end - 1
    return end


def upsert(text, name, params, info, new_name=None, comment=None, drop=()):
    """Creates or updates the model `name` (renamed to new_name if given). params/info: {key: value} to set,
    drop: litellm_params keys to remove. Keys not mentioned stay untouched."""
    lines = text.split("\n")
    b = find(text, name)
    if b is None:
        bs = blocks(text)
        if not any(TOP.match(x) and x.startswith("model_list") for x in lines):
            raise ValueError("config.yaml içinde model_list bulunamadı")
        if bs:
            indent, at = bs[-1]["indent"], bs[-1]["end"]
        else:
            indent = 2
            at = next(i for i, x in enumerate(lines) if x.startswith("model_list")) + 1
        new = ([""] if bs else []) + ([" " * indent + "# " + comment] if comment else []) + [" " * indent + "- model_name: " + scalar(new_name or name)]
        lines[at:at] = new
        start = at + len(new) - 1
        end = start + 1
    else:
        indent, start, end = b["indent"], b["start"], b["end"]
        if new_name and new_name != name:
            lines[start] = re.sub(r"(model_name:\s*)\S+", lambda m: m.group(1) + scalar(new_name), lines[start], count=1)
    for k in drop:
        end = _remove_in_section(lines, start, end, indent, "litellm_params", k)
    for k, v in params.items():
        end = _set_in_section(lines, start, end, indent, "litellm_params", k, v)
    for k, v in info.items():
        end = _set_in_section(lines, start, end, indent, "model_info", k, v)
    return "\n".join(lines)


def remove(text, name):
    b = find(text, name)
    if b is None:
        raise ValueError("Model bulunamadı: " + name)
    lines = text.split("\n")
    s, e = b["head"], b["end"]
    # take one blank separator line with it
    if s > 0 and not lines[s - 1].strip():
        s -= 1
    del lines[s:e]
    return "\n".join(lines)


def rename_in_lists(text, old, new):
    """Renames a model in flow lists such as default_key_generate_params.models: ["a", "b"] (outside model_list).
    new=None removes it."""
    def fix(m):
        items = [x.strip() for x in m.group(2).split(",") if x.strip()]
        out = []
        for x in items:
            if x.strip("'\"") == old:
                if new:
                    out.append(json.dumps(new))
            else:
                out.append(x)
        return m.group(1) + "[" + ", ".join(out) + "]"
    return re.sub(r"^(\s*models:\s*)\[([^\]]*)\]", fix, text, flags=re.M)


def set_env(text, var, value):
    """.env: replaces or appends VAR=value."""
    if not ENV.match(var):
        raise ValueError("Geçersiz değişken adı")
    lines = [x for x in (text or "").split("\n")]
    pat = re.compile(r"^\s*" + re.escape(var) + r"\s*=")
    for i, x in enumerate(lines):
        if pat.match(x):
            lines[i] = var + "=" + value
            return "\n".join(lines)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines + [var + "=" + value, ""])


def env_var_for(name, taken=()):
    base = "MODEL_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")[:40] + "_API_KEY"
    v, n = base, 2
    while v in taken:
        v, n = base[:-8] + "_%d_API_KEY" % n, n + 1
    return v


def compose_pass_env(text, service, var):
    """Makes sure the compose service gets VAR from .env: adds `- VAR=${VAR}` to its environment list.
    Returns (text, changed). ValueError if the service has no list-style environment."""
    lines = text.split("\n")
    svc = None
    for i, x in enumerate(lines):
        if re.match(r"^\s{2}" + re.escape(service) + r":\s*(#.*)?$", x):
            svc = i
            break
    if svc is None:
        raise ValueError("compose dosyasında servis yok: " + service)
    end = next((j for j in range(svc + 1, len(lines)) if re.match(r"^\s{0,2}\S", lines[j]) and lines[j].strip() and not lines[j].lstrip().startswith("#")), len(lines))
    body = "\n".join(lines[svc:end])
    if re.search(r"^\s*-?\s*" + re.escape(var) + r"\s*[=:]", body, re.M):
        return text, False
    env_i = next((j for j in range(svc + 1, end) if lines[j].strip() == "environment:"), None)
    if env_i is None:
        raise ValueError("compose dosyasında %s için environment listesi bulunamadı; %s değişkenini elle ekleyin" % (service, var))
    ind, last = None, env_i
    for j in range(env_i + 1, end):
        s = lines[j]
        if not s.strip() or s.lstrip().startswith("#"):
            continue
        if not s.lstrip().startswith("- "):
            break
        ind, last = len(s) - len(s.lstrip()), j
    if ind is None:
        raise ValueError("compose environment listesi boş veya liste biçiminde değil")
    lines.insert(last + 1, " " * ind + "- %s=${%s}   # added by Fulcrum" % (var, var))
    return "\n".join(lines), True
