import asyncio
import hashlib
import time
from collections import OrderedDict
import httpx
from typing import Dict, Any, Optional, List
from .tasks import LLMTask
from backend.config import config


class OllamaUnavailableError(Exception):
    pass


class LLMClient:
    def __init__(self, base_url: str = None):
        self.base_url = base_url or config.ollama_base_url
        self.task_model_map = {
            LLMTask.RESUME_PARSE: config.ollama_primary_model,
            LLMTask.JD_PARSE: config.ollama_primary_model,
            LLMTask.SCORE_JOB: config.ollama_primary_model,
            LLMTask.ANSWER_QUESTION: config.ollama_fast_model,
            LLMTask.WRITE_COVER_LETTER: config.ollama_primary_model,
            LLMTask.WRITE_RECRUITER_EMAIL: config.ollama_reasoning_model,
            LLMTask.ANALYZE_COMPANY: config.ollama_primary_model,
        }
        # Simple LRU cache implemented with OrderedDict
        self._cache: "OrderedDict[str, str]" = OrderedDict()
        self._cache_max = 500

        # Circuit-breaker state
        self._fail_count = 0
        self._failure_threshold = 5
        self._recovery_timeout = 60  # seconds
        self._open_until: Optional[float] = None

        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=60.0)

    def _cache_key(self, task: LLMTask, prompt: str) -> str:
        h = hashlib.md5(f"{task.value}:{prompt[:200]}".encode()).hexdigest()
        return h

    async def complete(self, task: LLMTask, prompt: str, system: str = "", max_tokens: int = 1000, temperature: float = 0.3) -> str:
        key = self._cache_key(task, prompt)
        # Circuit-breaker: if open, reject fast
        now = time.time()
        if self._open_until and now < self._open_until:
            raise OllamaUnavailableError("LLM circuit open; temporary failure")

        if key in self._cache:
            # promote to recent
            val = self._cache.pop(key)
            self._cache[key] = val
            return val

        model = self.task_model_map.get(task)
        try:
            resp_text = await self._call_ollama(model, prompt, system, max_tokens, temperature)
        except OllamaUnavailableError as e:
            # increment fail count and possibly trip circuit
            self._fail_count += 1
            if self._fail_count >= self._failure_threshold:
                self._open_until = time.time() + self._recovery_timeout
            raise

        # Success: reset failure counter
        self._fail_count = 0
        self._open_until = None

        # insert into LRU cache
        if key in self._cache:
            self._cache.pop(key)
        self._cache[key] = resp_text
        # trim
        while len(self._cache) > self._cache_max:
            self._cache.popitem(last=False)

        return resp_text

    async def embed(self, text: str):
        model = config.ollama_embed_model
        payload = {"model": model, "input": text}
        try:
            r = await self._client.post("/api/embeddings", json=payload)
            r.raise_for_status()
            data = r.json()
            # Ollama embedding shape may vary; attempt common patterns
            if isinstance(data, dict) and "embeddings" in data:
                return data["embeddings"]
            if isinstance(data, list) and len(data) > 0:
                return data[0].get("embedding") if isinstance(data[0], dict) else data[0]
            return []
        except Exception as e:
            raise OllamaUnavailableError(str(e))

    async def _call_ollama(self, model: str, prompt: str, system: str, max_tokens: int, temperature: float) -> str:
        """
        Minimal Ollama call wrapper. Adjust to match your local Ollama API (chat or generate endpoint).
        """
        payload = {
            "model": model,
            "prompt": {
                "system": system,
                "messages": [{"role": "user", "content": prompt}]
            },
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # Try posting to Ollama; handle common shapes and circuit-breaker
        try:
            r = await self._client.post("/api/generate", json=payload)
            r.raise_for_status()
            data = r.json()
            # common response shapes
            if isinstance(data, dict):
                if "text" in data:
                    return data["text"]
                if "result" in data:
                    return data["result"]
                # Ollama may return {"outputs": [{"content": "..."}]}
                if "outputs" in data and isinstance(data["outputs"], list) and data["outputs"]:
                    first = data["outputs"][0]
                    if isinstance(first, dict) and "content" in first:
                        return first["content"]
                return str(data)
            return str(data)
        except httpx.RequestError as e:
            raise OllamaUnavailableError(str(e))
        except httpx.HTTPStatusError as e:
            raise OllamaUnavailableError(str(e))
        except Exception as e:
            raise OllamaUnavailableError(str(e))


llm_client = LLMClient()
