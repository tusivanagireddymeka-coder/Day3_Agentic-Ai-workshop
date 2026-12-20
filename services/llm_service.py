"""Local Ollama LLM service with structured JSON enforcement, retries, and health probing."""

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Type, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from config import Config

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallResult:
    """Result wrapper for a structured LLM invocation."""

    success: bool
    data: Optional[BaseModel]
    raw_text: str
    model_used: str
    attempts: int
    duration_ms: int
    error: str = ""
    used_fallback: bool = False


class OllamaLLMService:
    """Client for local Ollama REST API with JSON parsing and Pydantic retries."""

    def __init__(
        self,
        base_url: str = Config.OLLAMA_BASE_URL,
        default_model: str = Config.DEFAULT_LLM_MODEL,
        health_timeout: float = Config.LLM_HEALTH_TIMEOUT,
        request_timeout: float = Config.LLM_REQUEST_TIMEOUT,
        max_retries: int = Config.MAX_LLM_RETRIES,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.health_timeout = health_timeout
        self.request_timeout = request_timeout
        self.max_retries = max_retries

    def check_health(self) -> Dict[str, Any]:
        """Check whether local Ollama daemon is reachable and list pulled models."""
        try:
            resp = requests.get(
                f"{self.base_url}/api/tags", timeout=self.health_timeout
            )
            resp.raise_for_status()
            payload = resp.json()
            models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
            return {
                "available": True,
                "base_url": self.base_url,
                "installed_models": models,
                "default_model": self.default_model,
                "error": "",
            }
        except Exception as exc:
            return {
                "available": False,
                "base_url": self.base_url,
                "installed_models": [],
                "default_model": self.default_model,
                "error": str(exc),
            }

    @staticmethod
    def extract_json_object(raw_text: str) -> Dict[str, Any]:
        """Extract and parse a JSON object from raw model output."""
        text = (raw_text or "").strip()
        if not text:
            raise ValueError("Empty response from LLM.")

        # Strip markdown fences if present
        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Fallback: locate outermost braces
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = text[start : end + 1]
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed

        raise ValueError("Could not parse a valid JSON object from LLM response.")

    def generate_structured(
        self,
        system_prompt: str,
        user_payload: Dict[str, Any],
        response_model: Type[T],
        model: Optional[str] = None,
        temperature: float = Config.LLM_TEMPERATURE,
    ) -> LLMCallResult:
        """Invoke Ollama /api/chat and validate output against a Pydantic schema."""
        target_model = (model or self.default_model).strip()
        start_ts = time.perf_counter()

        health = self.check_health()
        if not health["available"]:
            elapsed = int((time.perf_counter() - start_ts) * 1000)
            return LLMCallResult(
                success=False,
                data=None,
                raw_text="",
                model_used=target_model,
                attempts=0,
                duration_ms=elapsed,
                error=f"Ollama unavailable at {self.base_url}: {health['error']}",
                used_fallback=True,
            )

        # If exact requested model isn't pulled, try base tag match or first available model
        installed: List[str] = health.get("installed_models", [])
        if installed and target_model not in installed:
            prefix = target_model.split(":")[0]
            matching = [m for m in installed if m.startswith(prefix)]
            if matching:
                target_model = matching[0]
            else:
                elapsed = int((time.perf_counter() - start_ts) * 1000)
                return LLMCallResult(
                    success=False,
                    data=None,
                    raw_text="",
                    model_used=target_model,
                    attempts=0,
                    duration_ms=elapsed,
                    error=(
                        f"Requested Ollama model '{target_model}' is not pulled locally. "
                        f"Installed: {', '.join(installed)}. Run: ollama pull {target_model}"
                    ),
                    used_fallback=True,
                )

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    "Analyze the following structured JSON input and respond ONLY with a valid JSON object "
                    "matching the required output schema.\n\n"
                    f"{json.dumps(user_payload, indent=2)}"
                ),
            },
        ]

        last_error = ""
        last_raw = ""
        total_attempts = 1 + max(0, self.max_retries)

        for attempt in range(1, total_attempts + 1):
            try:
                resp = requests.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": False,
                        "format": "json",
                        "options": {
                            "temperature": temperature,
                            "num_ctx": 4096,
                        },
                    },
                    timeout=self.request_timeout,
                )
                resp.raise_for_status()
                body = resp.json()
                raw_content = body.get("message", {}).get("content", "")
                last_raw = raw_content

                parsed_dict = self.extract_json_object(raw_content)
                validated = response_model.model_validate(parsed_dict)

                elapsed = int((time.perf_counter() - start_ts) * 1000)
                return LLMCallResult(
                    success=True,
                    data=validated,
                    raw_text=raw_content,
                    model_used=target_model,
                    attempts=attempt,
                    duration_ms=elapsed,
                    used_fallback=False,
                )
            except (requests.RequestException, ValueError, ValidationError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                if attempt < total_attempts:
                    messages.append({"role": "assistant", "content": last_raw or "{}"})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your previous JSON failed validation with error:\n{last_error}\n\n"
                                "Return a corrected, complete JSON object strictly matching every required field and type."
                            ),
                        }
                    )

        elapsed = int((time.perf_counter() - start_ts) * 1000)
        return LLMCallResult(
            success=False,
            data=None,
            raw_text=last_raw,
            model_used=target_model,
            attempts=total_attempts,
            duration_ms=elapsed,
            error=f"Failed after {total_attempts} attempts: {last_error}",
            used_fallback=True,
        )
