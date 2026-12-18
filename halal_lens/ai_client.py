"""Small provider adapter for Groq and Gemini text/vision calls."""
from contextvars import ContextVar

from . import config

_provider_context = ContextVar("halal_lens_provider", default=None)


def select_provider(provider):
    provider = str(provider).strip().lower()
    if provider not in ("groq", "gemini"):
        raise ValueError("Provider must be 'groq' or 'gemini'")
    _provider_context.set(provider)


def current_provider():
    return _provider_context.get() or config.AI_PROVIDER


def configured(provider=None):
    provider = provider or current_provider()
    if provider == "gemini":
        return bool(config.GEMINI_API_KEY)
    if provider == "groq":
        return bool(config.GROQ_API_KEY)
    return False


def complete(kind, messages, image_bytes=None, timeout=30, temperature=0, json_mode=True):
    """Return generated text for either provider; callers still own parsing and validation."""
    provider = current_provider()
    if provider == "groq":
        if not config.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not configured")
        from .groq_client import chat
        kwargs = {"timeout": timeout, "temperature": temperature, "messages": messages}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if image_bytes:
            from .vision import shrink
            import base64
            encoded = base64.b64encode(shrink(image_bytes)).decode()
            kwargs["messages"] = [{"role": "user", "content": [
                {"type": "text", "text": messages[-1]["content"]},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
            ]}]
        response = chat("vision" if image_bytes else kind, **kwargs)
        return response.choices[0].message.content

    if provider == "gemini":
        if not config.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=config.GEMINI_API_KEY, http_options={"timeout": timeout * 1000})
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        prompt = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
        contents = [prompt]
        if image_bytes:
            from .vision import shrink
            contents.append(types.Part.from_bytes(data=shrink(image_bytes), mime_type="image/jpeg"))
        generation_options = {"temperature": temperature}
        if system:
            generation_options["system_instruction"] = system
        if json_mode:
            generation_options["response_mime_type"] = "application/json"
        generation = types.GenerateContentConfig(**generation_options)
        model = config.GEMINI_VISION_MODEL if image_bytes or kind == "vision" else config.GEMINI_TEXT_MODEL
        response = client.models.generate_content(model=model, contents=contents, config=generation)
        if not response.text:
            raise RuntimeError("Gemini returned an empty response")
        return response.text

    raise RuntimeError("AI_PROVIDER must be either 'groq' or 'gemini'")