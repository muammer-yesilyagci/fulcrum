<p align="center">
  <img src="docs/logo.svg" width="72" alt="Fulcrum logo">
</p>

<h1 align="center">Fulcrum</h1>

<p align="center"><b>An operations panel for self-hosted LLM servers</b><br>
Ollama · LiteLLM · Open WebUI · SGLang / vLLM</p>

<p align="center">
  <a href="https://github.com/muammer-yesilyagci/fulcrum/actions/workflows/ci.yml"><img src="https://github.com/muammer-yesilyagci/fulcrum/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT">
  <a href="README.tr.md">Türkçe</a>
</p>

![Live status](docs/screenshots/live.png)

You put a GPU server in the office, loaded a model into Ollama, put LiteLLM in front of it
for per-person API keys and gave everyone Open WebUI. Then the questions start: *Why is it
slow right now? Who is using it? Is someone stuck in a thinking loop? Can I fit two more
slots? Who has used up their quota? How much would this have cost on a cloud API?*

Fulcrum answers those from one page, and lets IT act on the answers without SSH.

## Features

- **Live status** – GPU load, VRAM, temperature and power; every Ollama slot (reading the
  prompt / writing / idle / possibly stuck); queue; tokens per second; the last hour as a
  chart; who is active right now; the latest requests with the reason for every error and
  the computer it came from.
- **Several models** – every model defined in LiteLLM is discovered automatically. Models
  on other machines are polled through their Prometheus `/metrics` (SGLang, vLLM), or through `/slots` for a llama.cpp
  server started without `--metrics`, and get the
  same live page: running / waiting requests, KV cache use, read and write speed, time to
  first token, 24-hour availability. Endpoints that need a key use the same key LiteLLM uses.
- **Remote model management** – add a model running on another machine, point an existing one to a
  new server or model, rotate its API key or remove it, from the Services page. Fulcrum connects first
  and reads the model list, context size, slot count and capabilities; on apply it backs up
  `config.yaml`, `.env` and the compose file, restarts LiteLLM, tests the model through LiteLLM
  (chat, tool call, Anthropic `/v1/messages`) and restores the backups if it does not answer.
  A renamed model keeps everyone's access; keys are written to `.env` only.
- **Usage** – requests, tokens, errors and rate-limit hits per period, per day and hour,
  per person and per model, with quota fill levels.
- **Users** – invite people (LiteLLM invitation links), create, block and delete keys, set
  parallel / per-minute limits and monthly token quotas (or unlimited), choose which models
  each person may use, approve Open WebUI sign-ups, and a *needs attention* list (quotas
  above 80 %, keys unused for 30 days, expiring invitations).
- **Services** – container state, restart buttons, live logs, host CPU / RAM / disk, and
  the other machines that serve models.
- **Model** – a slot × context calculator that predicts VRAM before you apply it. Applying
  rewrites the Ollama settings, reloads the model and rolls back automatically if it spills
  to the CPU.
- **Test** – speed test (generation, 20K / 60K prompt reading, parallel load) and a
  playground for every model.
- **Report** – weekly / monthly summary for management: users, usage mix, top users, and
  what the same traffic would have cost on a cloud API (live OpenRouter prices). Prints to PDF.
- **Watchdog** – loads the model again after a reboot or an Ollama restart, flags slots
  that look stuck, warns when the GPU runs hot.
- **Interface** – Turkish and English, light and dark theme, info bubbles on every metric,
  a TV-friendly live page that keeps itself up to date.

| | |
|---|---|
| ![Usage](docs/screenshots/usage.png) | ![Users](docs/screenshots/users.png) |
| ![Model](docs/screenshots/model.png) | ![Report](docs/screenshots/report.png) |

<details><summary>Dark theme</summary>

![Dark theme](docs/screenshots/live-dark.png)

</details>

## How it works

Fulcrum is a single FastAPI container with a vanilla-JS front end (no build step). It reads:

| Source | What for |
|---|---|
| `nvidia-smi` | GPU load, memory, temperature, power |
| llama-server `/slots` inside the Ollama container | what every slot is doing |
| LiteLLM admin API + its Postgres database | users, keys, limits, spend logs |
| `<api_base>/metrics` of remote models | live state of SGLang / vLLM engines |
| `/slots` of a remote llama.cpp server | busy slots and token rates when `/metrics` is off |
| Open WebUI's SQLite database | pending sign-ups |
| Docker socket and the stack's `docker-compose.yml` | containers, logs, restarts, slot/context changes |
| OpenRouter models API | cloud price equivalent in the report (cached 12 h) |

Its own state (one-minute samples, benchmarks, audit log) lives in a small SQLite file.

## Install

Requirements: a Linux GPU server with Docker, the NVIDIA container toolkit, and a stack of
Ollama + LiteLLM (with its Postgres database) + optionally Open WebUI, all in one
`docker-compose.yml`. A complete example is in [`examples/`](examples).

```bash
cd /srv/ai
git clone https://github.com/muammer-yesilyagci/fulcrum
cp fulcrum/.env.example .env            # or merge into your existing .env
# add the `fulcrum` service from fulcrum/examples/docker-compose.yml to your compose file
docker compose up -d --build fulcrum
```

Create the login password hash and put it into `.env` as `PANEL_PASSWORD_HASH`:

```bash
docker compose run --rm fulcrum python -c "import getpass; from app.logic import hash_password; print(hash_password(getpass.getpass()))"
docker compose up -d fulcrum
```

Then open `http://your-server:8090`.

All settings are environment variables; [`.env.example`](.env.example) lists and explains
them. The ones you will most likely change: `OLLAMA_MODEL` / `PUBLIC_MODEL` (your model),
`LITELLM_PUBLIC_URL` (for invitation links), `OPENROUTER_MODEL(S)` (report prices),
`GPU_MEM_GB` and the `VRAM_*` calibration for the Model page.

### Tips for the LiteLLM side

- Give models a symbolic price of **1M tokens = $1** (`input_cost_per_token: 0.000001`).
  LiteLLM budgets then behave like monthly token quotas and Fulcrum shows them that way.
- Set `ENABLE_FORWARD_USER_INFO_HEADERS=true` in Open WebUI and
  `user_header_name: X-OpenWebUI-User-Email` in LiteLLM to see web-chat usage per person.

## Security

- Fulcrum talks to the Docker socket, which is **root-equivalent on the host**. Run it only
  on a trusted network, for administrators.
- Password login (scrypt), signed session cookies, lock-out after repeated failures, a CSRF
  header on every state-changing request, and every action written to an audit log.
- It serves plain HTTP. Put a TLS reverse proxy (Caddy, nginx) in front of it when it
  leaves a trusted network.
- API keys of remote models are read from the stack's `.env` only into memory and never
  shown or logged. Keys typed into the panel are written only to `.env` (referenced from
  `config.yaml` as `os.environ/VAR`); the panel shows at most their last four characters.
- Managing remote models edits `config.yaml`, `.env` and the compose file in place (only the
  lines it manages; comments stay) and keeps the previous version next to each as `*.fulcrum-bak`.

## Development

```bash
pip install -r requirements.txt pytest
python -m pytest -q tests
```

The pure logic (parsing, estimates, rates, pricing) lives in `app/logic.py` and is covered by
the tests. The UI is plain HTML/CSS/JS in `app/static/`; translations are in
`app/static/i18n.js`, keyed by the Turkish text.

## License

[MIT](LICENSE)
