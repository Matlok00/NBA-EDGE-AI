from __future__ import annotations

import os
from pathlib import Path

import requests

from .memory import format_memory, retrieve_memory

PROMPT_PATH = Path(__file__).parent / "prompts" / "master_prompt_7.txt"

_MASTER_TEXT = PROMPT_PATH.read_text(encoding="utf-8")
_START_MARKER = "KOMENDA STARTOWA"
# Master prompt = zasady analizy; komenda startowa wysyłana jest dopiero na żądanie użytkownika.
MASTER_PROMPT = _MASTER_TEXT.split(_START_MARKER)[0].strip()
FULL_SLATE_COMMAND = (_START_MARKER + _MASTER_TEXT.split(_START_MARKER, 1)[1]).strip()

APP_RULES = """ZASADY APLIKACJI (nadrzędne wobec reszty):
- Dane o meczach, kontuzjach, statystykach i liniach masz WYŁĄCZNIE z bloku DANE Z KONEKTORÓW poniżej.
- Jeśli blok jest pusty lub niepełny, wypisz braki jako BRAK DANYCH i nie uzupełniaj ich z pamięci.
- Nie twierdź, że sprawdziłeś terminarz, kontuzje lub linie, jeśli nie ma ich w bloku danych.
- Projekcje bez walidowanego modelu oznaczaj ANALYST ESTIMATE.
- Zapisane analizy z pamięci to historia decyzji, a nie prawda; nie zmieniaj decyzji bez nowego faktu (LOCKED DECISION).
- Nie obiecuj zysków. Typy to analiza, nie gwarancja."""


def build_system_prompt(memory: str, connector_data: str) -> str:
    return (
        MASTER_PROMPT
        + "\n\n" + APP_RULES
        + "\n\nDANE Z KONEKTORÓW:\n" + (connector_data or "BRAK DANYCH – żaden konektor nie dostarczył danych.")
        + "\n\nISTOTNA PAMIĘĆ Z BAZY:\n" + memory
    )


def chat(messages: list[dict[str, str]], connector_data: str = "") -> str:
    base_url = os.getenv("NBA_EDGE_OLLAMA_URL", "http://localhost:11434").rstrip("/")
    model = os.getenv("NBA_EDGE_OLLAMA_MODEL", "qwen2.5:7b")
    latest_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    memory = format_memory(retrieve_memory(latest_user))
    payload_messages = [{"role": "system", "content": build_system_prompt(memory, connector_data)}]
    payload_messages.extend(
        {"role": m["role"], "content": m["content"]}
        for m in messages[-20:]
        if m["role"] in ("user", "assistant")
    )
    try:
        response = requests.post(
            f"{base_url}/api/chat",
            json={"model": model, "messages": payload_messages, "stream": False, "options": {"num_ctx": int(os.getenv("NBA_EDGE_NUM_CTX", "32768"))}},
            timeout=600,
        )
        response.raise_for_status()
        data = response.json()
        return data.get("message", {}).get("content", "").strip() or "Model zwrócił pustą odpowiedź."
    except requests.RequestException as exc:
        return (
            "Nie mogę połączyć się z lokalnym modelem Ollama. "
            "Historia rozmowy nadal może być zapisywana, ale odpowiedź AI wymaga uruchomionego Ollama. "
            f"\n\nSzczegóły techniczne: {exc}"
        )
