"""Model clients for E1: OpenRouter chat completions and the Claude Code CLI (`claude -p`).

Both return the same record: reply text, token usage, cost (USD), latency, retries, and which
model / provider actually answered.
"""

import json
import os
import pathlib
import subprocess
import tempfile
import time

import httpx

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}


def _record(**kw):
    base = {"text": None, "error": None, "model_served": None, "provider_served": None,
            "generation_id": None, "input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0,
            "output_tokens": 0, "reasoning_tokens": 0, "cost_usd": None, "cost_source": None,
            "latency_s": None, "api_latency_s": None, "retries": 0, "retry_wait_s": 0.0}
    base.update(kw)
    return base


def call_openrouter(cfg, system, user, defaults):
    """One chat completion. cfg: an entry of models.yaml `openrouter`."""
    content = system
    if cfg["model"].startswith("anthropic/"):
        # Anthropic needs an explicit cache breakpoint; others cache the prefix automatically.
        content = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    payload = {
        "model": cfg["model"],
        "messages": [{"role": "system", "content": content}, {"role": "user", "content": user}],
        "reasoning": {"effort": cfg["effort"]},
        "usage": {"include": True},
        "max_tokens": defaults["max_tokens"],
        "provider": {"allow_fallbacks": False, "require_parameters": True},
    }
    if cfg.get("provider"):
        payload["provider"]["order"] = [cfg["provider"]]
    if cfg.get("temperature"):
        payload["temperature"] = 0
    headers = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
               "X-Title": "ERP-Query E1"}

    retries, waited = 0, 0.0
    while True:
        t0 = time.perf_counter()
        try:
            r = httpx.post(OPENROUTER_URL, json=payload, headers=headers,
                           timeout=defaults["request_timeout_s"])
            latency = time.perf_counter() - t0
            body = r.json() if r.content else {}
            retryable = r.status_code in RETRY_STATUS or ("error" in body and not body.get("choices"))
            if r.status_code == 200 and body.get("choices"):
                break
            err = f"HTTP {r.status_code}: {json.dumps(body.get('error', body))[:300]}"
        except (httpx.TimeoutException, httpx.TransportError, json.JSONDecodeError) as e:
            latency, retryable, err = time.perf_counter() - t0, True, f"{type(e).__name__}: {e}"
        if not retryable or retries >= defaults["retries"]:
            return _record(error=err, latency_s=latency, retries=retries, retry_wait_s=waited)
        wait = min(60, 5 * 2 ** retries)
        time.sleep(wait)
        retries, waited = retries + 1, waited + wait

    u = body.get("usage") or {}
    return _record(
        text=body["choices"][0]["message"].get("content") or "",
        model_served=body.get("model"), provider_served=body.get("provider"),
        generation_id=body.get("id"),
        input_tokens=u.get("prompt_tokens", 0),
        cached_tokens=(u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0,
        cache_write_tokens=(u.get("prompt_tokens_details") or {}).get("cache_write_tokens", 0) or 0,
        output_tokens=u.get("completion_tokens", 0),
        reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0,
        cost_usd=u.get("cost"), cost_source="openrouter usage.cost",
        latency_s=latency, api_latency_s=latency, retries=retries, retry_wait_s=waited)


def claude_cost(usage, cfg, mult):
    """Cost from token counts × list price (the CLI's own figure is wrong for some models)."""
    pin, pout = cfg["price_in"] / 1e6, cfg["price_out"] / 1e6
    cc = usage.get("cache_creation") or {}
    w5 = cc.get("ephemeral_5m_input_tokens", 0)
    w1 = cc.get("ephemeral_1h_input_tokens", 0)
    if not cc:
        w5 = usage.get("cache_creation_input_tokens", 0)
    return (usage.get("input_tokens", 0) * pin
            + usage.get("cache_read_input_tokens", 0) * pin * mult["cache_read"]
            + w5 * pin * mult["cache_write_5m"] + w1 * pin * mult["cache_write_1h"]
            + usage.get("output_tokens", 0) * pout)


def call_claude(cfg, system_file, user, defaults, mult, auth="login"):
    """One `claude -p` call with tools off, run from an empty folder.
    auth "login" (default): the signed-in Claude account, with `--setting-sources project` so
    user-level settings, hooks and memory are not loaded (the empty folder has no project ones).
    auth "api-key": `--bare` with ANTHROPIC_API_KEY."""
    cmd = ["claude", "-p", "--model", cfg["model"], "--effort", cfg["effort"],
           "--system-prompt-file", str(system_file), "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json",
           "--max-budget-usd", str(defaults["claude_max_budget_usd"])]
    if auth == "api-key":
        cmd.insert(2, "--bare")
    else:
        cmd += ["--setting-sources", "project"]
    retries, waited = 0, 0.0
    with tempfile.TemporaryDirectory() as cwd:      # empty dir: no project CLAUDE.md
        while True:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, input=user, capture_output=True, text=True, cwd=cwd,
                               timeout=defaults["request_timeout_s"])
            latency = time.perf_counter() - t0
            try:
                out = json.loads(p.stdout)
            except json.JSONDecodeError:
                out = {"is_error": True, "result": (p.stderr or p.stdout)[:300]}
            if not out.get("is_error") and p.returncode == 0:
                break
            err = f"claude exit {p.returncode}: {str(out.get('result'))[:300]}"
            transient = any(k in err.lower() for k in ("overloaded", "rate", "529", "timeout", "500"))
            if not transient or retries >= defaults["retries"]:
                return _record(error=err, latency_s=latency, retries=retries, retry_wait_s=waited)
            wait = min(60, 5 * 2 ** retries)
            time.sleep(wait)
            retries, waited = retries + 1, waited + wait

    u = out.get("usage") or {}
    served = list((out.get("modelUsage") or {}).keys())
    return _record(
        text=out.get("result") or "",
        model_served=",".join(served), provider_served="anthropic (claude -p)",
        generation_id=out.get("session_id"),
        input_tokens=u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                     + u.get("cache_creation_input_tokens", 0),
        cached_tokens=u.get("cache_read_input_tokens", 0),
        cache_write_tokens=u.get("cache_creation_input_tokens", 0),
        output_tokens=u.get("output_tokens", 0),
        reasoning_tokens=(u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
        cost_usd=claude_cost(u, cfg, mult), cost_source="tokens x list price",
        cli_cost_usd=out.get("total_cost_usd"),
        latency_s=latency, api_latency_s=(out.get("duration_api_ms") or 0) / 1000,
        retries=retries, retry_wait_s=waited)
