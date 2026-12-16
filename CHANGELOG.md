# Changelog

## 1.8.2 — 2026-12-16

- Usage and report pages load in about a second instead of 15–25 seconds: whose a request is now comes from its key (owner and alias from the key table) instead of reading each request's large `metadata` field; the report reads the user agent with a single unpack per request

## 1.8.1 — 2026-12-08

- llama.cpp servers without `--metrics` now show context memory, cache hit and time to first token: memory from the tokens held by running requests in `/slots`, the other two from LiteLLM's request log (time to first token from streamed requests only)

## 1.8.0 — 2026-12-07

- Manage remote models from the Services page: add one, point an existing one to a new server or model, rotate its API key, or remove it. Fulcrum reads the model list, context, slot count and capabilities from the server first; applying backs up the LiteLLM config, `.env` and the compose file, restarts LiteLLM, tests the model through LiteLLM and restores the backups if it does not answer. Renaming moves everyone's access to the new name; `reasoning_effort` is dropped automatically for chat templates that reject it
- Pressing Enter in a dialog confirms it instead of cancelling

## 1.7.0 — 2026-12-07

- Remote llama.cpp servers started without `--metrics` get the live page too: busy slots and the number of slots come from `/slots`, write and read speed from the per-slot token counters

## 1.6.4 — 2026-12-07

- Skill approvals send LiteLLM's public host, so download links of published skills no longer point to the internal Docker name

## 1.6.3 — 2026-12-07

- Review Skills Hub submissions in the panel: description, file list and contents (scripts flagged), then approve and publish or reject with a reason; every decision goes to the audit log

## 1.6.2 — 2026-12-07

- Skills Hub submissions waiting for an admin review appear under *Needs attention*, with a link to the LiteLLM UI

## 1.6.1 — 2026-12-07

- Recent requests show the date together with the time

## 1.6.0 — 2026-12-03

First public release.

- Live status for the local Ollama model and for remote SGLang / vLLM models, with a
  separate live page per model and key-protected endpoints using LiteLLM's own keys
- Usage, users and keys (invitations, limits, monthly token quotas or unlimited, model
  access per person), services, slot × context calculator with automatic rollback,
  speed test and playground, management report with cloud price equivalent
- Error reasons and source computer for failed requests, stuck-slot detection, model
  autoload after restarts, GPU temperature warning
- Turkish / English interface (follows the browser language), light / dark theme
