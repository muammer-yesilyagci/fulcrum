"""Panel settings: all read from environment variables (docker-compose / .env)."""
import os


def _env(name, default=""):
    return os.environ.get(name, default)


class Settings:
    # Login
    panel_user = _env("PANEL_USER", "admin")
    panel_password_hash = _env("PANEL_PASSWORD_HASH")  # scrypt:<salt hex>:<hash hex>
    panel_secret = _env("PANEL_SECRET")
    session_hours = int(_env("PANEL_SESSION_HOURS", "8"))

    # LiteLLM
    litellm_url = _env("LITELLM_URL", "http://litellm:4000")
    litellm_public_url = _env("LITELLM_PUBLIC_URL", "http://localhost:4000")  # for invitation links
    litellm_master_key = _env("LITELLM_MASTER_KEY")
    database_url = _env("DATABASE_URL")
    web_key_alias = _env("WEB_KEY_ALIAS", "open-webui")
    litellm_config = _env("LITELLM_CONFIG", "/srv/ai/litellm/config.yaml")

    # Ollama
    ollama_url = _env("OLLAMA_URL", "http://ollama:11434")
    ollama_container = _env("OLLAMA_CONTAINER", "ollama")
    ollama_model = _env("OLLAMA_MODEL", "llama3.1:8b")
    public_model = _env("PUBLIC_MODEL", "llama3.1-8b")
    # The report's "cloud equivalent" is computed with this OpenRouter model's current price
    openrouter_model = _env("OPENROUTER_MODEL", "meta-llama/llama-3.1-8b-instruct")
    # Prices of other models: "model=openrouter/name,..." ; a leading ~ means not identical, closest model
    openrouter_models = _env("OPENROUTER_MODELS", "")

    # Open WebUI
    webui_db = _env("WEBUI_DB", "/webui/webui.db")

    # Docker compose
    compose_dir = _env("COMPOSE_DIR", "/srv/ai")
    compose_file = _env("COMPOSE_FILE_PATH", "/srv/ai/docker-compose.yml")
    services = [s.strip() for s in _env("PANEL_SERVICES", "ollama,litellm,litellm-db,open-webui").split(",") if s.strip()]

    # Panel's own data
    panel_db = _env("PANEL_DB", "/data/panel.db")

    # Thresholds
    gpu_temp_warn = int(_env("GPU_TEMP_WARN", "90"))
    gpu_mem_total_gb = float(_env("GPU_MEM_GB", "48"))
    stuck_minutes = int(_env("STUCK_MINUTES", "10"))
    stuck_tokens = int(_env("STUCK_TOKENS", "16000"))
    autoload = _env("PANEL_AUTOLOAD", "1") == "1"  # panel loads the model if it is not in memory (server boot, Ollama restart)
    quota_warn_pct = int(_env("QUOTA_WARN_PCT", "80"))
    unused_key_days = int(_env("UNUSED_KEY_DAYS", "30"))
    timezone = _env("PANEL_TZ", os.environ.get("TZ", "UTC"))


settings = Settings()
