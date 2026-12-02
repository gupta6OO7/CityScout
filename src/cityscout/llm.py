"""Gemini client: structured output into Pydantic models, one escalation step, per-call logging.

Models were picked from the live model list on 2026-12-02 (see README). Prices are paid-tier USD per
1M tokens (we run on the free tier, but log what it would cost).
"""
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from .db import ROOT
from .trace import lf

CHEAP = "gemini-3.5-flash-lite"
HEAVY = "gemini-3.8-flash"
PRICES = {   # input, cached input, output (thinking counts as output)
    CHEAP: (0.30, 0.03, 2.50),
    HEAVY: (0.75, 0.075, 3.75),   # introductory price until 2026-12-31
}
THINKING = {CHEAP: "MINIMAL", HEAVY: "LOW"}
MAX_OUT = 2048
RETRIES = 5          # on 429 / 5xx

CALLS = []           # one dict per model call; evals read and clear it
PACE_S = 0.0         # minimum seconds between calls (evals set it to stay inside free-tier limits)
HEAVY_ONLY = False   # evals: the "just use the big model" comparison
_client = None
_last = 0.0
slept = 0.0


class ModelError(Exception):
    """Output was blocked, cut off, empty or failed validation."""


class QuotaExhausted(Exception):
    """The daily request limit is used up; not retried."""


def client():
    global _client
    if _client is None:
        load_dotenv(ROOT / ".env")
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def cost(model, usage):
    p_in, p_cached, p_out = PRICES[model]
    cached = usage["cached"]
    return ((usage["input"] - cached) * p_in + cached * p_cached + (usage["output"] + usage["thoughts"]) * p_out) / 1e6


def _generate(model, system, prompt, schema):
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        max_output_tokens=MAX_OUT,
        temperature=0,
        thinking_config=types.ThinkingConfig(thinking_level=THINKING[model]),
    )
    for attempt in range(RETRIES + 1):
        try:
            return client().models.generate_content(model=model, contents=prompt, config=config)
        except errors.APIError as e:
            if e.code == 429 and "PerDay" in str(e.details):
                # The free tier's daily limit: retrying won't help until it resets (Pacific midnight).
                raise QuotaExhausted(f"daily Gemini quota used up for {model}") from e
            if attempt == RETRIES or not (e.code == 429 or (e.code or 0) >= 500):
                raise
            time.sleep(min(60, 5 * 2 ** attempt))


def _parse(resp, schema):
    """Check the finish reason and emptiness before reading; then validate with Pydantic."""
    if resp.prompt_feedback and resp.prompt_feedback.block_reason:
        raise ModelError(f"prompt blocked: {resp.prompt_feedback.block_reason}")
    if not resp.candidates:
        raise ModelError("no candidates")
    reason = resp.candidates[0].finish_reason
    if reason and reason != types.FinishReason.STOP:
        raise ModelError(f"finish reason {reason.name}")
    text = resp.text
    if not text or not text.strip():
        raise ModelError("empty response")
    try:
        return schema.model_validate_json(text)
    except ValidationError as e:
        raise ModelError(f"invalid output: {e.errors()[:3]}") from e


def _call(name, model, system, prompt, schema):
    global _last, slept
    wait = max(0.0, _last + PACE_S - time.monotonic())
    time.sleep(wait)              # pacing is not latency: evals subtract `slept`
    slept += wait
    _last = time.monotonic()
    t0 = time.perf_counter()
    with lf().start_as_current_observation(name=name, as_type="generation", model=model,
                                           input=prompt) as gen:
        resp = _generate(model, system, prompt, schema)
        ms = (time.perf_counter() - t0) * 1000
        u = resp.usage_metadata
        usage = {"input": u.prompt_token_count or 0, "output": u.candidates_token_count or 0,
                 "thoughts": u.thoughts_token_count or 0, "cached": u.cached_content_token_count or 0}
        rec = {"name": name, "model": model, **usage, "cost": cost(model, usage), "ms": round(ms), "ok": True}
        CALLS.append(rec)
        try:
            out = _parse(resp, schema)
        except ModelError as e:
            rec["ok"] = False
            gen.update(output=str(e), level="WARNING", usage_details=_lf_usage(usage),
                       cost_details={"total": rec["cost"]})
            raise
        gen.update(output=out.model_dump(), usage_details=_lf_usage(usage), cost_details={"total": rec["cost"]})
        return out


def _lf_usage(u):
    return {"input": u["input"] - u["cached"], "input_cached_tokens": u["cached"],
            "output": u["output"] + u["thoughts"]}


def structured(name, system, prompt, schema, heavy=False):
    """Cheap model first; if its output is blocked or invalid, retry once on the heavy model.
    heavy=True (or HEAVY_ONLY) goes straight to the heavy model.
    Returns (parsed object, used_heavy: bool). Raises ModelError if the heavy model fails too."""
    if heavy or HEAVY_ONLY:
        return _call(name + ".heavy", HEAVY, system, prompt, schema), True
    try:
        return _call(name, CHEAP, system, prompt, schema), False
    except ModelError:
        return _call(name + ".heavy", HEAVY, system, prompt, schema), True
