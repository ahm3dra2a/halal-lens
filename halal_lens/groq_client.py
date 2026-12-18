"""One place for all Groq chat calls. Finds a model your account can actually use:
tries your .env override first, then models your key really has access to (queried from Groq),
and skips to the next one on 'model not found / decommissioned'."""
import functools
import re

from . import config

EXCLUDE = ("whisper", "tts", "guard", "orpheus", "embed", "playai", "safeguard")
# Groq retires models often (e.g. the Llama 4 vision models). These are only a preference order;
# what really gets used is whatever your key can access. Check https://console.groq.com/docs/models
TEXT_PREF = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen/qwen3.6-27b"]
VISION_PREF = ["qwen/qwen3.8-27b", "qwen/qwen3.6-27b", "meta-models/muse-spark-open",
               "meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"]
VISION_HINT = re.compile(r"vision|llama-4|scout|maverick|qwen3\.\d|muse-spark|\bvl\b|pixtral|gemma-?3")
_working = {}


class GroqUnavailable(Exception):
    pass


@functools.lru_cache(maxsize=1)
def available_models():
    from groq import Groq
    try:
        return tuple(m.id for m in Groq(api_key=config.GROQ_API_KEY, timeout=10).models.list().data)
    except Exception:
        return ()


def candidates(kind):
    override = config.GROQ_VISION_MODEL if kind == "vision" else config.GROQ_TEXT_MODEL
    pref = VISION_PREF if kind == "vision" else TEXT_PREF
    avail = [m for m in available_models() if not any(x in m.lower() for x in EXCLUDE)]
    out = [_working.get(kind), override]
    if avail:
        out += [m for m in pref if m in avail]
        out += [m for m in avail if bool(VISION_HINT.search(m.lower())) == (kind == "vision")]
        out += avail  # last resort: try EVERYTHING the key can see (non-vision models just get skipped)
    else:
        out += pref
    return list(dict.fromkeys(m for m in out if m))


def parse_json(text):
    """Tolerant JSON reader: strips <think> blocks and code fences, takes the outermost {...}."""
    text = re.sub(r"<think>.*?</think>", "", str(text), flags=re.S)
    text = re.sub(r"```(json)?", "", text)
    a, b = text.find("{"), text.rfind("}")
    import json
    return json.loads(text[a:b + 1] if a != -1 and b > a else text)


def _model_problem(err):
    s = str(err).lower()
    return any(k in s for k in ("model_not_found", "does not exist", "decommissioned", "no access", "not supported",
                                "does not support", "image", "vision", "multimodal", "content must be a string", "deprecated"))


def chat(kind, timeout=30, **kwargs):
    """kind = 'text' | 'vision'. Returns the raw Groq response. Raises GroqUnavailable with a readable message."""
    from groq import Groq
    client = Groq(api_key=config.GROQ_API_KEY, timeout=timeout)
    last = None
    for model in candidates(kind):
        for use_json in (True, False):
            kw = dict(kwargs)
            if not use_json:
                kw.pop("response_format", None)
            try:
                resp = client.chat.completions.create(model=model, **kw)
                _working[kind] = model
                return resp
            except Exception as err:
                last = err
                s = str(err).lower()
                if use_json and "response_format" in kwargs and ("response_format" in s or "json" in s) and not _model_problem(err):
                    continue  # this model rejects JSON mode: retry once without it
                break
        if last is not None and not _model_problem(last):
            break  # auth, rate limit, network...: trying other models will not help
    if last is None:
        seen = ", ".join(available_models()) or "none (could not list models)"
        raise GroqUnavailable(f"No usable Groq {kind} model. Models your key can see: {seen}. "
                              f"Set GROQ_{kind.upper()}_MODEL in .env (see https://console.groq.com/docs/models).")
    raise GroqUnavailable(f"{type(last).__name__}: {str(last)[:300]}")
