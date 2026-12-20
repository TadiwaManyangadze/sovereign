"""Sovereign: redact PII, forward to a LOCAL model, restore values. Sign-in required."""
import os
import time
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from gateway.audit import AuditLog, verify as verify_audit
from gateway.auth import SESSION_ABSOLUTE, User, UserStore
from gateway.normalize import normalize
from gateway.prompts import SYSTEM_PROMPT
from gateway.redactor import redact, rehydrate
from gateway.surrogates import apply_surrogates, restorable, restore

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen2.5:1.5b")
BACKEND = os.getenv("BACKEND", "ollama")  # "ollama" | "echo" (no model needed)
# Limits that keep a small model from exhausting RAM or running on forever.
NUM_CTX = int(os.getenv("NUM_CTX", "1024"))
NUM_PREDICT = int(os.getenv("NUM_PREDICT", "256"))
# How personal data is hidden from the model: "placeholder" ([PERSON_1]) or "surrogate"
# (a realistic stand-in, swapped back afterwards). Compare them with evals/bench_model.py.
MASKING = os.getenv("MASKING", "placeholder")
# Undo tricks for hiding personal data (spaced digits, look-alike letters...) before detection.
NORMALIZE = os.getenv("NORMALIZE", "1") == "1"
# Off by default: measured to make qwen2.5:0.5b worse (see README, evals/results).
USE_SYSTEM_PROMPT = os.getenv("USE_SYSTEM_PROMPT", "0") == "1"
# Set COOKIE_SECURE=1 when the site is served over HTTPS (it must be, outside a test machine).
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
COOKIE_NAME = "sovereign_session"
LOGIN_FAILED = "Wrong username or password, or the account is temporarily locked."
STATIC = Path(__file__).parent / "static"
_key = os.getenv("AUDIT_KEY")
audit = AuditLog(os.getenv("AUDIT_LOG", "audit/audit.jsonl"), _key.encode() if _key else None)
store = UserStore(os.getenv("AUTH_DB", "auth/users.db"))

app = FastAPI(title="Sovereign", version="0.5.0")

# The page uses inline script and style, so those need 'unsafe-inline'. Everything else is locked
# to this origin, and the page cannot be framed (clickjacking).
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
       "form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    h = response.headers
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Cache-Control", "no-store")     # answers contain restored personal details
    if COOKIE_SECURE:                              # only meaningful (and only safe) over HTTPS
        h.setdefault("Strict-Transport-Security", "max-age=86400")
    return response


# ---------------------------------------------------------------- access control
def require_csrf(request: Request) -> None:
    """Browsers cannot add this header to a cross-site request without our consent."""
    if request.headers.get("x-requested-with") != "sovereign":
        raise HTTPException(403, "Missing request header.")


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE_NAME)
    user = store.get_session(token) if token else None
    if user is None:
        raise HTTPException(401, "Sign in required.")
    return user


def require_dpo(user: User = Depends(current_user)) -> User:
    if user.role != "dpo":
        raise HTTPException(403, "Only the data protection officer can do this.")
    return user


# ---------------------------------------------------------------- models
class Entity(BaseModel):
    kind: str
    start: int  # code-point offsets into normalized_prompt
    end: int
    placeholder: str


class ChatRequest(BaseModel):
    prompt: str


class LoginRequest(BaseModel):
    username: str
    password: str


class PreviewResponse(BaseModel):
    normalized_prompt: str
    sent_to_model: str
    redactions: dict[str, int]
    entities: list[Entity]


class ChatResponse(BaseModel):
    answer: str                 # model output with real values restored
    normalized_prompt: str      # the prompt after de-obfuscation; entity offsets refer to this
    sent_to_model: str          # exactly what the model saw (redacted)
    redactions: dict[str, int]  # counts per type
    entities: list[Entity]      # spans only, never the raw values
    unused_placeholders: list[str]  # redacted details the model did not mention, e.g. "[PERSON_1]"
    latency_ms: int
    backend: str


def _entities(findings) -> list[Entity]:
    return [Entity(kind=f.kind, start=f.start, end=f.end, placeholder=f.placeholder) for f in findings]


def _ollama_error(resp: httpx.Response) -> str:
    """Ollama's own error message (it only ever saw redacted text), shortened."""
    try:
        msg = resp.json().get("error", "")
    except ValueError:
        msg = resp.text
    return (msg or "no details")[:200]


async def generate(prompt: str) -> str:
    if BACKEND == "echo":
        return f"[echo backend] You asked: {prompt}"
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            body = {"model": MODEL, "prompt": prompt, "stream": False,
                    "options": {"num_ctx": NUM_CTX, "num_predict": NUM_PREDICT}}
            if USE_SYSTEM_PROMPT:
                body["system"] = SYSTEM_PROMPT
            r = await client.post(f"{OLLAMA_URL}/api/generate", json=body)
            r.raise_for_status()
            return r.json().get("response", "")
    except httpx.ConnectError:
        raise HTTPException(503, f"Cannot reach Ollama at {OLLAMA_URL}. Is it running?")
    except httpx.TimeoutException:
        raise HTTPException(504, "Model timed out. Try a smaller model or shorter prompt.")
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise HTTPException(503, f"Model '{MODEL}' not found. Run: ollama pull {MODEL}")
        raise HTTPException(
            502, f"Ollama returned HTTP {e.response.status_code}: {_ollama_error(e.response)}")


# ---------------------------------------------------------------- public routes
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ---------------------------------------------------------------- sign in / out
@app.post("/auth/login")
def login(req: LoginRequest, response: Response, _: None = Depends(require_csrf)):
    user, reason = store.authenticate(req.username, req.password)
    if user is None:
        # Log the name only if the account exists: a mistyped password in the username box
        # must never reach the log. Never log the password.
        audit.append("login_failed", user=store.known(req.username), reason=reason)
        raise HTTPException(401, LOGIN_FAILED)
    token = store.create_session(user.username)
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="strict", secure=COOKIE_SECURE,
                        max_age=SESSION_ABSOLUTE, path="/")
    audit.append("login", user=user.username)
    return {"username": user.username, "role": user.role}


@app.post("/auth/logout")
def logout(request: Request, response: Response, _: None = Depends(require_csrf)):
    token = request.cookies.get(COOKIE_NAME)
    user = store.get_session(token) if token else None
    if token:
        store.delete_session(token)
    response.delete_cookie(COOKIE_NAME, path="/")
    if user:
        audit.append("logout", user=user.username)
    return {"ok": True}


@app.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role}


# ---------------------------------------------------------------- signed-in routes
@app.post("/v1/preview", response_model=PreviewResponse)
async def preview(req: ChatRequest, user: User = Depends(current_user), _: None = Depends(require_csrf)):
    """Show what would be hidden. Never calls the model and never writes to the audit log."""
    text = normalize(req.prompt) if NORMALIZE else req.prompt
    clean, findings = redact(text)
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.kind] = counts.get(f.kind, 0) + 1
    return PreviewResponse(normalized_prompt=text, sent_to_model=clean, redactions=counts,
                           entities=_entities(findings))


@app.get("/audit/verify")
def audit_verify(user: User = Depends(require_dpo)):
    return verify_audit(audit.path, audit.key)


@app.get("/health")
async def health(user: User = Depends(current_user)):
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
async def chat(req: ChatRequest, user: User = Depends(current_user), _: None = Depends(require_csrf)):
    text = normalize(req.prompt) if NORMALIZE else req.prompt
    clean, findings = redact(text)
    maps = []
    if MASKING == "surrogate":
        clean, maps = apply_surrogates(text, findings)
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.kind] = counts.get(f.kind, 0) + 1

    t0 = time.perf_counter()
    meta = dict(user=user.username, backend=BACKEND, model="echo" if BACKEND == "echo" else MODEL,
                masking=MASKING, prompt_chars=len(req.prompt), redactions=counts)
    try:
        raw = await generate(clean)
    except HTTPException as e:
        audit.append("chat", status=f"error_{e.status_code}", **meta)
        raise
    latency = int((time.perf_counter() - t0) * 1000)
    if MASKING == "surrogate":
        answer = restore(raw, maps)
        unused = [m.label for m in maps if not restorable(m, raw)]
    else:
        answer = rehydrate(raw, findings)
        unused = [f.placeholder for f in findings if f.placeholder not in raw]
    audit.append("chat", status="ok", latency_ms=latency, unused=len(unused), **meta)  # fail closed

    return ChatResponse(
        answer=answer,
        normalized_prompt=text,
        sent_to_model=clean,
        redactions=counts,
        entities=_entities(findings),
        unused_placeholders=unused,
        latency_ms=latency,
        backend=BACKEND,
    )
