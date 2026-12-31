import json
from collections.abc import Sequence
from typing import Any

import requests

from ..application.ports import Vector
from ..domain.errors import ModelUnavailable

_EMBED_TIMEOUT = 300
_CHAT_TIMEOUT = 600  # the first call also loads the model, which is slow on a laptop
_CONTEXT_TOKENS = 4096  # rules, passages, rows, question and answer must all fit


class Ollama:
    """Runs the language model and the embedding model."""

    def __init__(self, url: str, chat_model: str, embed_model: str):
        self._url = url
        self._chat_model = chat_model
        self._embed_model = embed_model

    # nomic-embed-text was trained with these prefixes and needs one on every text

    def embed_chunks(self, texts: Sequence[str]) -> list[Vector]:
        return self._embed([f"search_document: {text}" for text in texts])

    def embed_question(self, text: str) -> Vector:
        return self._embed([f"search_query: {text}"])[0]

    def write(self, rules: str, prompt: str) -> str:
        return self._chat(rules, prompt)

    def fill_in(self, rules: str, prompt: str, fields: dict[str, dict]) -> dict[str, Any]:
        schema = {"type": "object", "properties": fields, "required": list(fields)}
        text = self._chat(rules, prompt, format=schema)
        try:
            reply = json.loads(text)
            return {name: reply[name] for name in fields}
        except (ValueError, KeyError, TypeError) as error:
            raise ModelUnavailable("Ollama sent a reply in the wrong shape.") from error

    def is_online(self) -> bool:
        try:
            return requests.get(f"{self._url}/api/tags", timeout=3).ok
        except requests.RequestException:
            return False

    def missing_models(self) -> list[str]:
        """The models that still have to be pulled."""
        installed = {model["name"] for model in self._call("GET", "/api/tags", timeout=5)["models"]}
        return [
            name
            for name in (self._embed_model, self._chat_model)
            # Ollama lists a model without a tag as "name:latest"
            if installed.isdisjoint({name, f"{name}:latest"})
        ]

    def _embed(self, texts: list[str]) -> list[Vector]:
        body = {"model": self._embed_model, "input": texts}
        return self._call("POST", "/api/embed", json=body, timeout=_EMBED_TIMEOUT)["embeddings"]

    def _chat(self, rules: str, prompt: str, **extra: Any) -> str:
        body = {
            "model": self._chat_model,
            "messages": [
                {"role": "system", "content": rules},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "think": False,  # answering directly is faster on a CPU
            "options": {"temperature": 0, "num_ctx": _CONTEXT_TOKENS},
            **extra,
        }
        reply = self._call("POST", "/api/chat", json=body, timeout=_CHAT_TIMEOUT)
        return reply["message"]["content"].strip()

    def _call(self, method: str, path: str, timeout: int, **body: Any) -> dict[str, Any]:
        try:
            reply = requests.request(method, self._url + path, timeout=timeout, **body)
            reply.raise_for_status()
            return reply.json()
        except requests.RequestException as error:
            raise ModelUnavailable("Ollama is not responding.") from error
