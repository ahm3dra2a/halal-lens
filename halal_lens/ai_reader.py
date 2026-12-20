"""Label-reading AI providers for the Halal Lens app: selected provider first, other as backup.

Plain REST (no SDKs). The AI only COPIES text from the photo; halal/haram is decided by the
local rules in app.py, never here.

Fallback policy
  * The preferred provider fails -> try the other configured provider.
  * Gemini tries the configured model, then the next models in the chain on 404/429/5xx
    (Google retires model names often, so a single hard-coded name is a trap).
  * If every attempt fails a ReadError is raised whose message is safe to show to the user.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field

import requests

# The env overrides exist so tests can point at a local mock server; leave them unset in real use.
GROQ_BASE = os.environ.get("HALAL_LENS_GROQ_BASE", "https://api.groq.com/openai/v1")
GEMINI_BASE = os.environ.get("HALAL_LENS_GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")
# Checked against Google's deprecation page (Dec 2026): gemini-2.5-flash is retired/auto-routed.
DEFAULT_GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash")
# Statuses where trying another Gemini model can help (the model is gone, busy or over quota).
_NEXT_MODEL_STATUSES = {400, 404, 408, 429, 500, 502, 503, 504}


def parse_json_loose(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        parsed = json.loads(m.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("the reply is not a JSON object")
    return parsed


class ProviderError(Exception):
    """One failed attempt against one provider/model."""

    def __init__(self, provider: str, model: str, status: int | None, detail: str):
        super().__init__(f"{provider} {model}: {status or 'error'} {detail}")
        self.provider, self.model, self.status, self.detail = provider, model, status, detail

    def short(self) -> str:
        if self.status == 429:
            why = "rate limit reached (429)"
        elif self.status in (401, 403):
            why = f"request refused ({self.status}) — check the key, region or quota"
        elif self.status == 404:
            why = "model not found (404)"
        elif self.status and self.status >= 500:
            why = f"service error ({self.status})"
        elif self.status:
            why = f"error {self.status}"
        else:
            why = self.detail or "no response"
        return f"{self.provider}: {why}"


class ReadError(Exception):
    """Every configured provider failed. str(e) is a user-safe summary."""

    def __init__(self, attempts: list[ProviderError], hint: str = ""):
        self.attempts = attempts
        seen, parts = set(), []
        for a in attempts:
            s = a.short()
            if s not in seen:
                seen.add(s)
                parts.append(s)
        text = "Could not read the photo. " + "; ".join(parts) + "."
        super().__init__(text + (" " + hint if hint else ""))


@dataclass
class ReadOutcome:
    data: dict
    provider: str            # "Groq" | "Gemini"
    model: str
    fallback: bool = False   # True when the preferred provider failed and this one answered
    attempts: list = field(default_factory=list)

    @property
    def label(self) -> str:
        name = f"{self.provider} (backup)" if self.fallback else self.provider
        return f"{name} · {self.model}"


# ---------------------------------------------------------------------------
# Provider calls
# ---------------------------------------------------------------------------
def call_groq(images_b64: list[str], key: str, model: str, prompt: str, timeout: int = 60) -> dict:
    content = [{"type": "text", "text": prompt}]
    content += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in images_b64]
    payload = {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0,
               "max_completion_tokens": 2000, "response_format": {"type": "json_object"}}
    if model.startswith("qwen/"):
        payload["reasoning_effort"] = "none"   # fast answer, JSON only
    headers = {"Authorization": f"Bearer {key}"}
    try:
        resp = requests.post(f"{GROQ_BASE}/chat/completions", json=payload, headers=headers, timeout=timeout)
        # If the model rejects an optional field, drop it and retry.
        for opt in ("reasoning_effort", "response_format"):
            if resp.status_code == 400 and opt in payload:
                payload.pop(opt)
                resp = requests.post(f"{GROQ_BASE}/chat/completions", json=payload, headers=headers, timeout=timeout)
        resp.raise_for_status()
        return parse_json_loose(resp.json()["choices"][0]["message"]["content"])
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        raise ProviderError("Groq", model, status, (exc.response.text[:160] if exc.response is not None else "")) from exc
    except requests.Timeout as exc:
        raise ProviderError("Groq", model, None, "timed out") from exc
    except requests.RequestException as exc:
        raise ProviderError("Groq", model, None, "network error") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderError("Groq", model, None, "reply could not be understood") from exc


def call_gemini(images_b64: list[str], key: str, model: str, prompt: str, timeout: int = 60) -> dict:
    """One Gemini attempt. Gemini 3.x ignores `temperature`, so only 2.x gets it; 3.x gets a thinking level."""
    url = f"{GEMINI_BASE}/models/{model}:generateContent"
    parts = [{"text": prompt}] + [{"inlineData": {"mimeType": "image/jpeg", "data": b}} for b in images_b64]
    config = {"responseMimeType": "application/json", "maxOutputTokens": 4096}
    if model.startswith("gemini-3"):
        config["thinkingConfig"] = {"thinkingLevel": "low"}
    else:
        config["temperature"] = 0
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}   # key in header, never in the URL
    try:
        resp = requests.post(url, json=body, headers=headers, timeout=timeout)
        if resp.status_code == 400 and "thinkingConfig" in config:   # an older/newer model may not accept it
            config.pop("thinkingConfig")
            resp = requests.post(url, json=body, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
        candidates = payload.get("candidates") or []
        if not candidates:
            block = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise ProviderError("Gemini", model, None, f"no answer ({block})")
        texts = [p["text"] for p in (candidates[0].get("content") or {}).get("parts", [])
                 if p.get("text") and not p.get("thought")]
        if not texts:
            raise ProviderError("Gemini", model, None, "empty reply")
        return parse_json_loose("".join(texts))
    except ProviderError:
        raise
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        raise ProviderError("Gemini", model, status, (exc.response.text[:160] if exc.response is not None else "")) from exc
    except requests.Timeout as exc:
        raise ProviderError("Gemini", model, None, "timed out") from exc
    except requests.RequestException as exc:
        raise ProviderError("Gemini", model, None, "network error") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderError("Gemini", model, None, "reply could not be understood") from exc


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def gemini_model_chain(configured: str | None) -> list[str]:
    chain = [m.strip() for m in (configured or "").split(",") if m.strip()]
    for model in DEFAULT_GEMINI_MODELS:
        if model not in chain:
            chain.append(model)
    return chain


def read_label(images_b64, prompt, *, groq_key="", groq_model="", gemini_key="", gemini_model="",
               primary="groq", sleep=time.sleep) -> ReadOutcome:
    """Read label photos with the preferred provider, falling back to the other one if it fails."""
    order = ["gemini", "groq"] if str(primary).lower() == "gemini" else ["groq", "gemini"]
    available = [p for p in order if (groq_key and groq_model if p == "groq" else gemini_key)]
    if not available:
        raise ReadError([], "No AI key is configured. Add a Groq or Gemini key, or use 'Paste ingredients'.")

    attempts: list[ProviderError] = []
    for index, provider in enumerate(available):
        fallback = index > 0
        if provider == "groq":
            try:
                try:
                    data = call_groq(list(images_b64), groq_key, groq_model, prompt)
                except ProviderError as exc:
                    if exc.status != 429 or len(available) > 1:
                        raise
                    # Groq is the only provider and is rate-limiting: pause briefly, then try once more.
                    sleep(2.0)
                    data = call_groq(list(images_b64), groq_key, groq_model, prompt)
                return ReadOutcome(data, "Groq", groq_model, fallback, attempts)
            except ProviderError as exc:
                attempts.append(exc)
        else:
            for model in gemini_model_chain(gemini_model):
                try:
                    data = call_gemini(list(images_b64), gemini_key, model, prompt)
                    return ReadOutcome(data, "Gemini", model, fallback, attempts)
                except ProviderError as exc:
                    attempts.append(exc)
                    if exc.status in (401, 403):      # the key itself is refused: other models won't help
                        break
                    if exc.status is None and exc.detail != "reply could not be understood":
                        break                         # network down / timeout: don't wait 3x
                    if exc.status is not None and exc.status not in _NEXT_MODEL_STATUSES:
                        break

    hint = ""
    if "gemini" not in available:
        hint = "Add a GEMINI_API_KEY to enable Gemini as a primary or backup provider."
    raise ReadError(attempts, hint)
