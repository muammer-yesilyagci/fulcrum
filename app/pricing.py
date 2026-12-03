"""OpenRouter prices: for the cloud equivalent in the report. Refreshed every 12 hours; if unreachable, the last fetched price is used."""
import time

import httpx

from . import logic, store
from .config import settings

URL = "https://openrouter.ai/api/v1/models"
MAX_AGE = 12 * 3600


def get_prices():
    """{model: {in, out, model, name, approx, fetched, stale}} ; in/out None where the price could not be fetched."""
    want = logic.parse_price_map(settings.openrouter_models, settings.public_model, settings.openrouter_model)
    ids = [o for o, _ in want.values()]
    empty = lambda o: {"in": None, "out": None, "model": o, "name": o}
    cached = store.get("openrouter_prices") or {}
    err = False
    if not all(o in cached and time.time() - cached[o].get("fetched", 0) < MAX_AGE for o in ids):
        try:
            r = httpx.get(URL, timeout=10)
            r.raise_for_status()
            j = r.json()
            for o in ids:
                # keep the last known price of a model removed from the OpenRouter list
                cached[o] = dict(logic.parse_openrouter_price(j, o) or cached.get(o) or empty(o), fetched=int(time.time()))
            store.put("openrouter_prices", cached)
        except Exception:
            err = True
    return {k: dict(cached.get(o) or empty(o), approx=ap, stale=err) for k, (o, ap) in want.items()}
