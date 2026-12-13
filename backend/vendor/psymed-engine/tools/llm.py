"""One structured-output model call, cached for replay, behind a provider-neutral interface.

Every agent (writer, revision, critic, dimension coder) calls `call()`. It knows
nothing about prompts: it takes a system text, a user text and a JSON schema,
and returns the parsed JSON object plus metadata. The provider is chosen by
`model_cfg["provider"]` (rules/generation.yaml, rules/dimension-coding.yaml, or
a run's 00-run.yaml):

  anthropic_bedrock  Claude on Amazon Bedrock (AWS `default` profile)   working (alias: `bedrock`)
  anthropic          Claude on the Anthropic API (ANTHROPIC_API_KEY)    implemented, not yet run
  openai             OpenAI API                                         implemented (ASI, local)
  gemini             Google Gemini API                                  placeholder: see _gemini

The contract an adapter must meet is in process/80-engine-contract.md
("Model providers") and in the docstring of `_openai` below.

Caching and replay. Every request is keyed by the SHA-256 of everything that
shapes it (provider, model, effort, max_tokens, system, user, schema). The
response is stored under the run's gen/cache/<key>.json; a later call with the
same key returns it, and `replay=True` refuses to call the model at all. A run
replayed from its cache is byte-identical; a fresh run is a new draw. For
Claude on Bedrock the provider is left out of the key, so caches made before
providers existed still replay.

Credentials. A credential or permission failure stops the run with the failing
call named. Nothing falls back to another account, key or provider.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

BEDROCK = ("anthropic_bedrock", "bedrock")


def request_key(req: dict) -> str:
    return hashlib.sha256(json.dumps(req, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def call(*, label: str, system: str, user: str, schema: dict, effort: str | None, model_cfg: dict,
         cache_dir: Path, replay: bool = False, draw: int | str | None = None) -> tuple[dict, dict]:
    """`draw` separates independent samples of the same request (it is part of the
    cache key, not sent to the model)."""
    provider = model_cfg.get("provider", "anthropic_bedrock")
    req = {"model": model_cfg["id"], "max_tokens": model_cfg["max_tokens"], "effort": effort,
           "system": system, "user": user, "schema": schema}
    if provider not in BEDROCK:
        req["provider"] = provider
    if draw is not None:
        req["draw"] = draw
    key = request_key(req)
    path = cache_dir / f"{key}.json"
    if path.exists():
        c = json.loads(path.read_text())
        return c["data"], {**c["meta"], "from_cache": True}
    if replay:
        sys.exit(f"replay: no cached response for {label} (request {key})")
    adapter = ADAPTERS.get(provider)
    if adapter is None:
        sys.exit(f"{label}: unknown model provider {provider!r} (known: {', '.join(ADAPTERS)})")
    t0 = time.time()
    tries = 1 + int(model_cfg.get("refusal_retries", 0))
    for attempt in range(1, tries + 1):               # the same model again; the fallback (if any) only on the last try
        cfg = model_cfg if attempt == tries else {k: v for k, v in model_cfg.items() if k != "refusal_fallback"}
        try:
            data, text, meta = adapter(label=label, system=system, user=user, schema=schema, effort=effort, cfg=cfg)
            break
        except Refused as e:
            if attempt == tries:
                sys.exit(f"{e} after {tries} tries")
            print(f"WARNING {e}; trying again ({attempt + 1} of {tries})", file=sys.stderr)
    meta = {**meta, "refused_tries": attempt - 1}
    meta = {"label": label, "request_key": key, **meta, "seconds": round(time.time() - t0, 1)}
    if provider not in BEDROCK:
        meta["provider"] = provider
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"meta": meta, "request": {k: v for k, v in req.items() if k != "schema"},
                                "data": data, "raw_text": text}, indent=2, ensure_ascii=False) + "\n")
    return data, {**meta, "from_cache": False}


# ------------------------------------------------------------------ adapters
# Each adapter: (label, system, user, schema, effort, cfg) -> (data, raw_text, meta).
#   data      the parsed JSON object, matching `schema`
#   raw_text  the model's text as returned (stored in the cache for audit)
#   meta      {"model", "effort", "stop_reason", "request_id", "usage": {"input_tokens", "output_tokens", ...},
#              "served_by_fallback"}; anything else useful may be added
# and must sys.exit() with a plain message on: bad or missing credentials, a refusal, output cut off
# at max_tokens, or output that is not valid JSON. Never retry on another account, key or provider.

class Refused(Exception):
    """The model declined. Opus 5.5 sometimes stops a writer call partway with `reasoning_extraction`
    and accepts the same request on another draw (2026-12-01), so call() retries before giving up."""


def _claude(*, label, system, user, schema, effort, cfg):
    """Claude, on Bedrock (`anthropic_bedrock`) or the Anthropic API (`anthropic`), one SDK for both.

    Structured output via output_config.format (JSON schema); effort via output_config.effort;
    an optional client-side refusal fallback model (cfg["refusal_fallback"]). Non-streaming: the
    fallback middleware does not support streaming on Bedrock."""
    import anthropic
    from anthropic import AnthropicBedrock, BetaFallbackState, BetaRefusalFallbackMiddleware

    on_bedrock = cfg.get("provider", "anthropic_bedrock") in BEDROCK
    if on_bedrock:
        fix = "Refresh the AWS credentials for the `default` profile and re-run."
    else:
        fix = "Set ANTHROPIC_API_KEY for the Anthropic account and re-run."
        if not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit(f"{label}: provider `anthropic` needs ANTHROPIC_API_KEY in the environment. {fix}")
    mw = [BetaRefusalFallbackMiddleware([{"model": cfg["refusal_fallback"]}])] if cfg.get("refusal_fallback") else []
    client = (AnthropicBedrock(aws_region=cfg["region"], timeout=cfg["timeout_s"], middleware=mw) if on_bedrock
              else anthropic.Anthropic(timeout=cfg["timeout_s"], middleware=mw))
    output_config = {"format": {"type": "json_schema", "schema": schema}}
    if effort:
        output_config["effort"] = effort
    try:
        with BetaFallbackState():
            r = client.beta.messages.create(
                model=cfg["id"], max_tokens=cfg["max_tokens"], system=system,
                messages=[{"role": "user", "content": user}], output_config=output_config)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        sys.exit(f"{label}: {'Bedrock' if on_bedrock else 'the Anthropic API'} refused the credentials "
                 f"({e.status_code}): {e.message}\n{fix}")
    except Exception as e:  # botocore credential errors surface as plain exceptions
        if on_bedrock and ("credential" in str(e).lower() or "token" in type(e).__name__.lower()):
            sys.exit(f"{label}: AWS credentials unavailable ({type(e).__name__}): {e}\n{fix}")
        raise
    if r.stop_reason == "refusal":
        raise Refused(f"{label}: the model declined (refusal, {getattr(r.stop_details, 'category', None)})"
                      + (", including the fallback model" if mw else ""))
    if r.stop_reason == "max_tokens":
        sys.exit(f"{label}: output hit max_tokens ({cfg['max_tokens']}); raise it in the model settings")
    text = next(b.text for b in r.content if b.type == "text")
    u = r.usage
    meta = {"model": r.model, "effort": effort, "stop_reason": r.stop_reason,
            "request_id": getattr(r, "_request_id", None),
            "usage": {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                      "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", None)},
            "requested_model": cfg["id"],
            # The middleware's own marker was not set when it served the fallback (2026-12-01), so
            # compare the model that answered with the one asked for (Bedrock ids carry a prefix).
            "served_by_fallback": bool(r.model) and not cfg["id"].endswith(r.model)}
    if meta["served_by_fallback"]:
        print(f"WARNING {label}: {cfg['id']} declined; answered by the fallback model {r.model}", file=sys.stderr)
    return json.loads(text), text, meta


def _openai(*, label, system, user, schema, effort, cfg):
    """OpenAI adapter for ASI (local addition: the package ships this as a placeholder).
    Credentials from OPENAI_API_KEY only.

    ASI note: standard mode's safety check pins a Claude model id (rules/generation.yaml
    `standard.safety_model`). OpenAI cannot serve that id, so when it reaches this adapter the call
    uses the run's own model, passed in by the app as PSYMED_MODEL_ID."""
    from openai import OpenAI, AuthenticationError, PermissionDeniedError, BadRequestError, APIStatusError

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit(f"{label}: provider `openai` needs OPENAI_API_KEY in the environment.")

    model = cfg["id"]
    if "claude" in model.lower() or "anthropic" in model.lower():
        model = os.environ.get("PSYMED_MODEL_ID", "")
        if not model:
            sys.exit(f"{label}: the engine asked for {cfg['id']!r}, which OpenAI cannot serve. "
                     "Set PSYMED_MODEL_ID to an OpenAI model id.")
    timeout = cfg.get("timeout_s", 600)
    reasoning_models = ("o1", "o3", "o4", "gpt-5")
    is_reasoning = model.lower().startswith(reasoning_models)
    # Reasoning models count thinking tokens against the cap, so allow more room.
    cap = 64000 if is_reasoning else 16384
    max_tokens = min(int(cfg.get("max_tokens", cap)), cap)
    client = OpenAI(timeout=timeout)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": "engine_output", "strict": True, "schema": schema},
    }
    create_kwargs = {"model": model, "messages": messages, "response_format": response_format}
    if effort and is_reasoning:
        create_kwargs["reasoning_effort"] = effort

    def _create(token_kw: dict):
        return client.chat.completions.create(**create_kwargs, **token_kw)

    try:
        try:
            r = _create({"max_tokens": max_tokens})
        except BadRequestError as e:
            if "max_completion_tokens" not in str(e).lower() and "unsupported parameter" not in str(e).lower():
                raise
            r = _create({"max_completion_tokens": max_tokens})
    except (AuthenticationError, PermissionDeniedError) as e:
        sys.exit(f"{label}: the OpenAI API refused the credentials ({e.status_code}): {e.message}\n"
                 "Set OPENAI_API_KEY for this account and re-run.")
    except APIStatusError as e:
        sys.exit(f"{label}: OpenAI API error ({e.status_code}): {e.message}")

    choice = r.choices[0]
    if choice.finish_reason in ("length", "max_tokens"):
        sys.exit(f"{label}: output hit max_tokens ({max_tokens}); raise it in the model settings")
    if choice.finish_reason == "content_filter":
        raise Refused(f"{label}: the model declined (content_filter)")
    text = (choice.message.content or "").strip()
    if not text:
        sys.exit(f"{label}: the model returned empty output (finish_reason={choice.finish_reason})")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        sys.exit(f"{label}: output was not valid JSON ({e})")
    u = r.usage
    meta = {
        "model": r.model,
        "effort": effort,
        "stop_reason": choice.finish_reason,
        "request_id": getattr(r, "id", None),
        "usage": {
            "input_tokens": getattr(u, "prompt_tokens", None),
            "output_tokens": getattr(u, "completion_tokens", None),
        },
        "served_by_fallback": False,
    }
    return data, text, meta


def _gemini(*, label, system, user, schema, effort, cfg):
    """PLACEHOLDER for the Google Gemini API. Same contract as `_openai`: the official Google Gen AI
    SDK, key from the environment, `system` as the system instruction, a JSON response constrained
    by `schema` (Gemini accepts a subset of JSON Schema: check it, and adapt the schema in this
    adapter, not in the prompts), `effort` mapped to a thinking setting if the model has one."""
    sys.exit(f"{label}: provider `gemini` is a placeholder; implement llm._gemini "
             "(see process/80-engine-contract.md, 'Model providers')")


ADAPTERS = {"anthropic_bedrock": _claude, "bedrock": _claude, "anthropic": _claude,
            "openai": _openai, "gemini": _gemini}
