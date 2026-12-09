"""Sovereign: redact PII, forward to a LOCAL model (Ollama), restore values."""
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from gateway.redactor import redact, rehydrate

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen2.5:1.5b")
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Sovereign", version="0.2.0")


class ChatRequest(BaseModel):
    prompt: str


class ChatResponse(BaseModel):
    answer: str            # model output with real values restored
    sent_to_model: str     # exactly what the model saw (already redacted)
    redactions: dict[str, int]  # counts only


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    clean, findings = redact(req.prompt)
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.kind] = counts.get(f.kind, 0) + 1

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": MODEL, "prompt": clean, "stream": False},
            )
            r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Local model unavailable")

    answer = rehydrate(r.json().get("response", ""), findings)
    return ChatResponse(answer=answer, sent_to_model=clean, redactions=counts)