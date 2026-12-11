# ============================================================
# KEYSEC Nexus Intelligence — AI Service Layer
# File: services/ai_service.py
# ============================================================
# Central abstraction for all LLM interactions.
# Supports Ollama, LM Studio, vLLM, and any OpenAI-compatible
# local endpoint. Swap models by changing config only.
#
# Design goals:
#   - One class to rule all LLM calls
#   - Synchronous interface (Flask-friendly)
#   - Structured JSON output with fallback parsing
#   - Streaming support for long generations
#   - Full error handling with graceful degradation
# ============================================================

import json
import time
import logging
import hashlib
from typing import Any, Generator

import httpx

logger = logging.getLogger(__name__)


class AIService:
    """
    Unified AI service for KEYSEC Nexus.

    Abstracts Ollama and OpenAI-compatible local LLM servers
    behind a single interface. All services (nexus, slang,
    narrative, etc.) call this class — never the LLM directly.

    Usage:
        ai = AIService(app.config)
        result = ai.generate("Analyze this communication: ...")
        structured = ai.generate_json("Extract entities from: ...", schema=...)
    """

    def __init__(self, config: dict):
        """
        Args:
            config: Flask app.config dict (or any dict with LLM_* keys)
        """
        import os
        self.provider     = config.get("LLM_PROVIDER_NAME", "ollama")
        self.model        = config.get("LLM_MODEL_NAME", "llama3.2")
        self.base_url     = config.get("LLM_BASE_URL", "http://127.0.0.1:11434")

        # Force OLLAMA_HOST — required on Windows where localhost resolution differs
        import os
        os.environ["OLLAMA_HOST"] = self.base_url
        self.api_key      = config.get("LLM_API_KEY")
        self.client_type  = config.get("LLM_CLIENT_TYPE", "ollama")
        self.temperature  = config.get("LLM_TEMPERATURE", 0.3)
        self.max_tokens   = config.get("LLM_MAX_TOKENS", 2048)
        self.timeout      = config.get("LLM_TIMEOUT", 120)
        self.json_mode    = config.get("LLM_JSON_MODE", False)

        # Build HTTP client (used for openai_compatible providers)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        self._http = httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=self.timeout,
        )

        logger.info(
            f"AIService initialized | provider={self.provider} | "
            f"model={self.model} | url={self.base_url}"
        )

    # ============================================================
    # PUBLIC INTERFACE
    # ============================================================

    def generate(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
        max_tokens: int = None,
    ) -> str:
        """
        Generate a text response from the LLM.

        Args:
            prompt:      User/task prompt
            system:      System prompt (role/context)
            temperature: Override default temperature
            max_tokens:  Override default max tokens

        Returns:
            Generated text string, or error message on failure.
        """
        t_start = time.time()
        try:
            if self.client_type == "ollama":
                result = self._ollama_generate(prompt, system, temperature, max_tokens)
            else:
                result = self._openai_generate(prompt, system, temperature, max_tokens)

            elapsed = round(time.time() - t_start, 2)
            logger.debug(f"LLM generate | model={self.model} | {elapsed}s | {len(result)} chars")
            return result

        except Exception as e:
            logger.error(f"LLM generate failed | model={self.model} | error={e}")
            return f"[AI Error: {str(e)}]"

    def generate_json(
        self,
        prompt: str,
        system: str = None,
        schema_hint: str = None,
        temperature: float = None,
        retries: int = 2,
    ) -> dict | list | None:
        """
        Generate a structured JSON response from the LLM.

        Attempts native JSON mode if model supports it,
        otherwise parses JSON from the text response with
        multiple fallback strategies.

        Args:
            prompt:      User/task prompt (should request JSON output)
            system:      System prompt
            schema_hint: Description of expected JSON structure
                         (appended to prompt to guide the model)
            temperature: Override (lower = more consistent JSON)
            retries:     Number of retry attempts on parse failure

        Returns:
            Parsed dict or list, or None on failure.
        """
        # Build a JSON-focused system prompt
        json_system = self._build_json_system(system, schema_hint)

        # Lower temperature for structured output
        temp = temperature if temperature is not None else min(self.temperature, 0.1)

        for attempt in range(retries + 1):
            try:
                raw = self.generate(prompt, system=json_system, temperature=temp)
                parsed = self._parse_json_response(raw)
                if parsed is not None:
                    return parsed
                logger.warning(f"JSON parse attempt {attempt+1} failed, retrying...")
            except Exception as e:
                logger.error(f"generate_json error attempt {attempt+1}: {e}")

        logger.error(f"generate_json failed after {retries+1} attempts")
        return None

    def stream_generate(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
    ) -> Generator[str, None, None]:
        """
        Stream LLM output token by token.
        Use in routes that support Server-Sent Events (SSE).

        Yields:
            Text chunks as they arrive from the LLM.
        """
        try:
            if self.client_type == "ollama":
                yield from self._ollama_stream(prompt, system, temperature)
            else:
                yield from self._openai_stream(prompt, system, temperature)
        except Exception as e:
            logger.error(f"stream_generate error: {e}")
            yield f"[Stream Error: {e}]"

    def check_health(self) -> dict:
        """
        Ping the LLM server and verify the configured model is available.

        Returns:
            dict with keys: ok (bool), provider, model, message
        """
        try:
            if self.client_type == "ollama":
                return self._ollama_health()
            else:
                return self._openai_health()
        except Exception as e:
            return {
                "ok": False,
                "provider": self.provider,
                "model": self.model,
                "message": str(e),
            }

    def get_model_info(self) -> dict:
        """Return active model metadata for the admin UI."""
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "client_type": self.client_type,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "json_mode": self.json_mode,
        }

    def prompt_hash(self, prompt: str) -> str:
        """Generate SHA-256 hash of a prompt for audit trail."""
        return hashlib.sha256(prompt.encode()).hexdigest()[:16]

    # ============================================================
    # OLLAMA IMPLEMENTATION
    # ============================================================

    def _ollama_generate(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
        max_tokens: int = None,
    ) -> str:
        """Call Ollama /api/generate endpoint."""
        import ollama, os
        os.environ["OLLAMA_HOST"] = self.base_url

        client = ollama.Client(host=self.base_url)

        options = {
            "temperature": temperature if temperature is not None else self.temperature,
            "num_predict": max_tokens if max_tokens is not None else self.max_tokens,
        }

        kwargs = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": options,
        }
        if system:
            kwargs["system"] = system

        response = client.generate(**kwargs)
        return response["response"].strip()

    def _ollama_stream(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
    ) -> Generator[str, None, None]:
        """Stream from Ollama /api/generate."""
        import ollama
        client = ollama.Client(host=self.base_url)

        options = {
            "temperature": temperature if temperature is not None else self.temperature,
        }

        kwargs = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": options,
        }
        if system:
            kwargs["system"] = system

        for chunk in client.generate(**kwargs):
            if chunk.get("response"):
                yield chunk["response"]

    def _ollama_health(self) -> dict:
        """Check Ollama server and model availability."""
        import ollama
        client = ollama.Client(host=self.base_url)

        try:
            models = client.list()
            model_names = [m["name"] for m in models.get("models", [])]

            # Check if our model is pulled
            model_available = any(
                self.model in name for name in model_names
            )

            return {
                "ok": model_available,
                "provider": self.provider,
                "model": self.model,
                "available_models": model_names,
                "message": (
                    f"Model '{self.model}' ready."
                    if model_available
                    else f"Model '{self.model}' not found. Run: ollama pull {self.model}"
                ),
            }
        except Exception as e:
            return {
                "ok": False,
                "provider": self.provider,
                "model": self.model,
                "message": f"Ollama not reachable at {self.base_url}: {e}",
            }

    # ============================================================
    # OPENAI-COMPATIBLE IMPLEMENTATION
    # (LM Studio, vLLM, custom endpoints)
    # ============================================================

    def _openai_generate(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
        max_tokens: int = None,
    ) -> str:
        """Call OpenAI-compatible /v1/chat/completions endpoint."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else self.temperature,
            "max_tokens": max_tokens if max_tokens is not None else self.max_tokens,
            "stream": False,
        }

        # Request JSON mode if model supports it
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}

        resp = self._http.post("/v1/chat/completions", json=payload)
        resp.raise_for_status()

        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    def _openai_stream(
        self,
        prompt: str,
        system: str = None,
        temperature: float = None,
    ) -> Generator[str, None, None]:
        """Stream from OpenAI-compatible endpoint."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else self.temperature,
            "stream": True,
        }

        with self._http.stream("POST", "/v1/chat/completions", json=payload) as resp:
            for line in resp.iter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    try:
                        chunk = json.loads(line[6:])
                        delta = chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            yield delta
                    except json.JSONDecodeError:
                        continue

    def _openai_health(self) -> dict:
        """Check OpenAI-compatible server health."""
        try:
            resp = self._http.get("/v1/models")
            resp.raise_for_status()
            models = [m["id"] for m in resp.json().get("data", [])]
            return {
                "ok": True,
                "provider": self.provider,
                "model": self.model,
                "available_models": models,
                "message": f"Server reachable. {len(models)} model(s) available.",
            }
        except Exception as e:
            return {
                "ok": False,
                "provider": self.provider,
                "model": self.model,
                "message": f"Server not reachable at {self.base_url}: {e}",
            }

    # ============================================================
    # JSON PARSING UTILITIES
    # ============================================================

    def _build_json_system(self, system: str = None, schema_hint: str = None) -> str:
        """Build a system prompt that strongly encourages JSON output."""
        base = (
            "You are a precision data extraction system. "
            "You MUST respond with valid JSON only. "
            "No explanations, no markdown, no code fences. "
            "Output ONLY the raw JSON object or array."
        )
        if system:
            base = f"{system}\n\n{base}"
        if schema_hint:
            base = f"{base}\n\nExpected structure: {schema_hint}"
        return base

    def _parse_json_response(self, raw: str) -> dict | list | None:
        """
        Parse JSON from LLM response using multiple strategies.
        LLMs often wrap JSON in markdown fences or add extra text.
        """
        if not raw:
            return None

        # Strategy 1: Direct parse
        try:
            return json.loads(raw.strip())
        except json.JSONDecodeError:
            pass

        # Strategy 2: Strip markdown code fences
        cleaned = raw.strip()
        if "```json" in cleaned:
            cleaned = cleaned.split("```json")[1].split("```")[0].strip()
        elif "```" in cleaned:
            cleaned = cleaned.split("```")[1].split("```")[0].strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # Strategy 3: Find first { or [ and parse from there
        for start_char, end_char in [('{', '}'), ('[', ']')]:
            start = raw.find(start_char)
            if start != -1:
                # Find matching close bracket
                end = raw.rfind(end_char)
                if end > start:
                    try:
                        return json.loads(raw[start:end+1])
                    except json.JSONDecodeError:
                        continue

        logger.warning(f"Could not parse JSON from response: {raw[:200]}...")
        return None

    def __repr__(self) -> str:
        return f"<AIService provider={self.provider} model={self.model}>"
