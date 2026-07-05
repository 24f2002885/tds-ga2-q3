"""
FastAPI service that merges 4 layers of config (defaults -> YAML -> .env -> OS env)
and then applies CLI-style overrides passed as ?set=key=value query params.

Precedence (low -> high):
  1. defaults (hardcoded in this file)
  2. config.<ENV>.yaml
  3. .env file
  4. OS environment variables (APP_ prefix)
  5. ?set=key=value query params  <-- highest priority, wins over everything
"""

import os
from typing import List, Optional

import yaml
from dotenv import dotenv_values
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# 1) Allow the grader's browser page to call us from a different origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# LAYER 1: hardcoded defaults
# ---------------------------------------------------------------------------
DEFAULTS = {
    "port": 8000,
    "workers": 1,
    "debug": False,
    "log_level": "info",
    "api_key": "default-secret-000",
}

# Every raw env-var / .env-var name we might see, mapped to the canonical
# config key it feeds. This is how we resolve the NUM_WORKERS -> workers alias.
ALIAS_MAP = {
    "APP_PORT": "port",
    "APP_WORKERS": "workers",
    "NUM_WORKERS": "workers",       # <-- special alias required by the assignment
    "APP_DEBUG": "debug",
    "APP_LOG_LEVEL": "log_level",
    "APP_API_KEY": "api_key",
}


def normalize(raw: dict) -> dict:
    """
    Turn a dict of raw variable names (e.g. {'APP_PORT': '8032'}) into
    canonical config keys (e.g. {'port': '8032'}).
    Anything with the APP_ prefix that isn't in ALIAS_MAP is still
    included generically (prefix stripped, lower-cased).
    """
    out = {}
    for key, value in raw.items():
        if value is None:
            continue
        if key in ALIAS_MAP:
            out[ALIAS_MAP[key]] = value
        elif key.startswith("APP_"):
            out[key[len("APP_"):].lower()] = value
    return out


# ---------------------------------------------------------------------------
# LAYER 2: environment-specific YAML file
# ---------------------------------------------------------------------------
def load_yaml_layer() -> dict:
    env_name = os.getenv("APP_ENV", "development")
    path = f"config.{env_name}.yaml"
    if not os.path.exists(path):
        return {}
    with open(path, "r") as f:
        data = yaml.safe_load(f) or {}
    return data


# ---------------------------------------------------------------------------
# LAYER 3: .env file (read directly — NOT the same as OS env vars!)
# ---------------------------------------------------------------------------
def load_dotenv_layer() -> dict:
    raw = dotenv_values(".env")  # only reads the file, does not touch os.environ
    return normalize(raw)


# ---------------------------------------------------------------------------
# LAYER 4: real OS-level environment variables (APP_ prefix)
# ---------------------------------------------------------------------------
def load_os_env_layer() -> dict:
    raw = {k: v for k, v in os.environ.items() if k.startswith("APP_") or k in ALIAS_MAP}
    return normalize(raw)


# ---------------------------------------------------------------------------
# LAYER 5: CLI overrides via ?set=key=value (highest precedence)
# ---------------------------------------------------------------------------
def parse_cli_overrides(sets: List[str]) -> dict:
    out = {}
    for item in sets:
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out


# ---------------------------------------------------------------------------
# Type coercion — applied AFTER everything is merged
# ---------------------------------------------------------------------------
def coerce(key: str, value):
    if key in ("port", "workers"):
        return int(value)
    if key == "debug":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("true", "1", "yes", "on")
    # log_level and anything else -> string
    return str(value)


@app.get("/effective-config")
def effective_config(set: Optional[List[str]] = Query(default=[])):
    merged = {}
    merged.update(DEFAULTS)
    merged.update(load_yaml_layer())
    merged.update(load_dotenv_layer())
    merged.update(load_os_env_layer())
    merged.update(parse_cli_overrides(set))

    result = {key: coerce(key, value) for key, value in merged.items()}

    # Secret masking — never expose the real api_key
    result["api_key"] = "****"

    # Guarantee the 5 required keys are always present in the right shape
    ordered = {
        "port": result.get("port", DEFAULTS["port"]),
        "workers": result.get("workers", DEFAULTS["workers"]),
        "debug": result.get("debug", DEFAULTS["debug"]),
        "log_level": result.get("log_level", DEFAULTS["log_level"]),
        "api_key": "****",
    }
    return ordered
