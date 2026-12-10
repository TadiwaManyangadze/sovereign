"""Sovereign: redact PII, forward to a LOCAL model, restore values."""
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from gateway.redactor import redact, rehydrate

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen2.5:1.5b")
BACKEND = os.getenv("BACKEND", "ollama")  # "ollama" | "echo" (no model needed)
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Sovereign", version="0.3.0")


class Entity(BaseModel):
    kind: str
    start: int  # code-point offsets into the original prompt
    end: int
    placeholder: str


class ChatRequest(BaseModel):
    prompt: str


class ChatResponse(BaseModel):
    answer: str                 # model output with real values restored
    sent_to_model: str          # exactly what the model saw (redacted)
    redactions: dict[str, int]  # counts per type
    entities: list[Entity]      # spans only, never the raw values
    latency_ms: int
    backend: str


async def generate(prompt: str) -> str:
    if BACKEND == "echo":
        return f"[echo backend] You asked: {prompt}"
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": MODEL, "prompt": prompt, "stream": False},
            )
            r.raise_for_status()
            return r.json().get("response", "")
    except httpx.ConnectError:
        raise HTTPException(503, f"Cannot reach Ollama at {OLLAMA_URL}. Is it running?")
    except httpx.TimeoutException:
        raise HTTPException(504, "Model timed out. Try a smaller model or shorter prompt.")
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise HTTPException(503, f"Model '{MODEL}' not found. Run: ollama pull {MODEL}")
        raise HTTPException(502, f"Ollama returned HTTP {e.response.status_code}")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
async def health():
    if BACKEND == "echo":
        return {"status": "ok", "backend": "echo", "model": "echo"}
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{OLLAMA_URL}/api/tags")
            r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", [])]
    except httpx.HTTPError:
        return {"status": "offline", "backend": "ollama", "model": MODEL}
    present = any(n == MODEL or n.split(":")[0] == MODEL for n in names)
    return {"status": "ok" if present else "model_missing",
            "backend": "ollama", "model": MODEL}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    clean, findings = redact(req.prompt)
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.kind] = counts.get(f.kind, 0) + 1

    t0 = time.perf_counter()
    raw = await generate(clean)
    latency = int((time.perf_counter() - t0) * 1000)

    return ChatResponse(
        answer=rehydrate(raw, findings),
        sent_to_model=clean,
        redactions=counts,
        entities=[Entity(kind=f.kind, start=f.start, end=f.end,
                         placeholder=f.placeholder) for f in findings],
        latency_ms=latency,
        backend=BACKEND,
    )