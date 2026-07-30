"""Provider-agnostic LLM client.

Reads AI_PROVIDER from settings and dispatches to the appropriate provider.
Supported providers:
  openrouter  → api.openrouter.ai (OpenAI-compatible endpoint)
  openai      → api.openai.com
  gemini      → Google Generative AI SDK
  anthropic   → Anthropic Messages API

Usage:
    client = LlmClient()
    response_text = client.chat(messages=[
        {"role": "user", "content": "Hello"}
    ], json_mode=True)

Swapping providers requires only .env changes — no code edits.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional

import requests

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider defaults
# ---------------------------------------------------------------------------
_PROVIDER_DEFAULTS: Dict[str, str] = {
    "openrouter": "google/gemma-3-27b-it:free",
    "openai":     "gpt-4o-mini",
    "gemini":     "gemini-1.5-flash",
    "anthropic":  "claude-3-haiku-20240307",
    "groq":       "llama-3.3-70b-versatile",
}

_OPENAI_COMPAT_BASE: Dict[str, str] = {
    "openrouter": "https://openrouter.ai/api/v1",
    "openai":     "https://api.openai.com/v1",
    "groq":       "https://api.groq.com/openai/v1",
}

MAX_RETRIES = 3
RETRY_BACKOFF = [1, 3, 7]  # seconds


class LlmClient:
    """Provider-agnostic LLM wrapper.

    Config keys read from settings (all optional, have defaults):
      AI_PROVIDER          str   openrouter | openai | gemini | anthropic | groq
      AI_API_KEY           str   API key for the chosen provider
      AI_MODEL             str   model slug; uses provider default if blank
      AI_FALLBACK_MODELS   str   comma-separated fallbacks (openai-compat only)
      AI_HTTP_REFERER      str   X-HTTP-Referer header (openrouter only)
      AI_APP_NAME          str   X-Title header (openrouter only)
    """

    def __init__(self) -> None:
        self.provider = (getattr(settings, "AI_PROVIDER", "") or "openrouter").strip().lower()
        self.api_key  = (getattr(settings, "AI_API_KEY",  "") or "").strip()
        raw_model     = (getattr(settings, "AI_MODEL",    "") or "").strip()
        self.model    = raw_model or _PROVIDER_DEFAULTS.get(self.provider, "")
        raw_fallbacks = (getattr(settings, "AI_FALLBACK_MODELS", "") or "").strip()
        self.fallback_models: List[str] = [
            m.strip() for m in raw_fallbacks.split(",") if m.strip()
        ]
        self.http_referer = (getattr(settings, "AI_HTTP_REFERER", "") or "").strip()
        self.app_name     = (getattr(settings, "AI_APP_NAME", "prosario") or "prosario").strip()

        # Validate
        if not self.api_key:
            logger.warning(
                "LlmClient: AI_API_KEY is empty. "
                "AI Discovery features will be unavailable."
            )

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        json_mode: bool = False,
        model_override: Optional[str] = None,
        temperature: float = 0.3,
    ) -> str:
        """Send a chat request and return the assistant's text response.

        Args:
            messages:       List of {"role": "...", "content": "..."} dicts.
            json_mode:      Instruct the model to respond with valid JSON.
            model_override: Override the configured model for this call only.
            temperature:    Sampling temperature.

        Returns:
            The assistant's text response (stripped).

        Raises:
            RuntimeError: If all retries / fallbacks are exhausted.
        """
        if self.provider in ("openrouter", "openai", "groq"):
            return self._chat_openai_compat(
                messages, json_mode=json_mode,
                model_override=model_override, temperature=temperature,
            )
        if self.provider == "gemini":
            return self._chat_gemini(
                messages, json_mode=json_mode,
                model_override=model_override, temperature=temperature,
            )
        if self.provider == "anthropic":
            return self._chat_anthropic(
                messages, json_mode=json_mode,
                model_override=model_override, temperature=temperature,
            )
        raise ValueError(f"Unknown AI_PROVIDER: {self.provider!r}")

    def chat_json(self, messages: List[Dict[str, str]], **kwargs) -> Any:
        """Convenience: call chat with json_mode=True and parse the result."""
        raw = self.chat(messages, json_mode=True, **kwargs)
        raw = raw.strip()
        # Strip markdown code fences if the model wrapped JSON in them
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw.strip())

    # ------------------------------------------------------------------
    # OpenAI-compatible dispatch (OpenRouter + OpenAI share this path)
    # ------------------------------------------------------------------

    def _chat_openai_compat(
        self,
        messages: List[Dict[str, str]],
        *,
        json_mode: bool,
        model_override: Optional[str],
        temperature: float,
    ) -> str:
        base_url = _OPENAI_COMPAT_BASE[self.provider]
        headers: Dict[str, str] = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
        }
        if self.provider == "openrouter":
            if self.http_referer:
                headers["HTTP-Referer"] = self.http_referer
            if self.app_name:
                headers["X-Title"] = self.app_name

        models_to_try = [model_override or self.model] + self.fallback_models

        last_exc: Optional[Exception] = None
        for model in models_to_try:
            payload: Dict[str, Any] = {
                "model":       model,
                "messages":    messages,
                "temperature": temperature,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}

            for attempt, backoff in enumerate(RETRY_BACKOFF):
                try:
                    resp = requests.post(
                        f"{base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                        timeout=60,
                    )
                    if resp.status_code == 429:
                        logger.warning("LlmClient: rate-limited on %s, retrying in %ds", model, backoff)
                        time.sleep(backoff)
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    return (content or "").strip()
                except requests.HTTPError as exc:
                    last_exc = exc
                    logger.warning("LlmClient: HTTP %s on model %s (attempt %d): %s",
                                   resp.status_code, model, attempt + 1, exc)
                    if resp.status_code < 500:
                        break  # client error — skip retries for this model
                    time.sleep(backoff)
                except Exception as exc:
                    last_exc = exc
                    logger.warning("LlmClient: error on model %s (attempt %d): %s",
                                   model, attempt + 1, exc)
                    time.sleep(backoff)

        raise RuntimeError(
            f"LlmClient: all models exhausted for provider {self.provider}. "
            f"Last error: {last_exc}"
        )

    # ------------------------------------------------------------------
    # Gemini dispatch
    # ------------------------------------------------------------------

    def _chat_gemini(
        self,
        messages: List[Dict[str, str]],
        *,
        json_mode: bool,
        model_override: Optional[str],
        temperature: float,
    ) -> str:
        try:
            import google.generativeai as genai  # type: ignore
        except ImportError:
            raise RuntimeError("google-generativeai package not installed.")

        genai.configure(api_key=self.api_key)
        model_name = model_override or self.model or "gemini-1.5-flash"

        generation_config: Dict[str, Any] = {"temperature": temperature}
        if json_mode:
            generation_config["response_mime_type"] = "application/json"

        model_obj = genai.GenerativeModel(
            model_name=model_name,
            generation_config=generation_config,
        )

        # Convert messages to Gemini format
        history = []
        system_text = ""
        for msg in messages:
            role, content = msg["role"], msg["content"]
            if role == "system":
                system_text = content
                continue
            gemini_role = "model" if role == "assistant" else "user"
            history.append({"role": gemini_role, "parts": [content]})

        if system_text and history:
            first = history[0]
            first["parts"] = [system_text + "\n\n" + first["parts"][0]]

        last_exc: Optional[Exception] = None
        for attempt, backoff in enumerate(RETRY_BACKOFF):
            try:
                chat = model_obj.start_chat(history=history[:-1] if len(history) > 1 else [])
                response = chat.send_message(history[-1]["parts"][0] if history else "")
                return (response.text or "").strip()
            except Exception as exc:
                last_exc = exc
                logger.warning("LlmClient[gemini] attempt %d failed: %s", attempt + 1, exc)
                time.sleep(backoff)

        raise RuntimeError(f"LlmClient[gemini]: all retries exhausted. Last: {last_exc}")

    # ------------------------------------------------------------------
    # Anthropic dispatch
    # ------------------------------------------------------------------

    def _chat_anthropic(
        self,
        messages: List[Dict[str, str]],
        *,
        json_mode: bool,
        model_override: Optional[str],
        temperature: float,
    ) -> str:
        model_name = model_override or self.model or "claude-3-haiku-20240307"
        headers = {
            "x-api-key":         self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type":      "application/json",
        }

        # Separate system message
        system_content = ""
        user_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_content = msg["content"]
            else:
                user_messages.append(msg)

        json_hint = " Respond with valid JSON only." if json_mode else ""
        if system_content and json_hint:
            system_content += json_hint

        payload: Dict[str, Any] = {
            "model":       model_name,
            "max_tokens":  2048,
            "temperature": temperature,
            "messages":    user_messages,
        }
        if system_content:
            payload["system"] = system_content

        last_exc: Optional[Exception] = None
        for attempt, backoff in enumerate(RETRY_BACKOFF):
            try:
                resp = requests.post(
                    "https://api.anthropic.com/v1/messages",
                    headers=headers,
                    json=payload,
                    timeout=60,
                )
                if resp.status_code == 429:
                    time.sleep(backoff)
                    continue
                resp.raise_for_status()
                data = resp.json()
                return (data["content"][0]["text"] or "").strip()
            except Exception as exc:
                last_exc = exc
                logger.warning("LlmClient[anthropic] attempt %d failed: %s", attempt + 1, exc)
                time.sleep(backoff)

        raise RuntimeError(f"LlmClient[anthropic]: all retries exhausted. Last: {last_exc}")
