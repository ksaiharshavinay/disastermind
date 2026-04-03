"""
DisasterMind - Offline-First AI Assistant for Emergency Responders
Powered by Gemma 4 via Ollama

Run locally, no internet required after setup.
"""

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import ollama
import json
import re
from pathlib import Path
from prompts.system_prompts import SYSTEM_PROMPTS

app = FastAPI(title="DisasterMind", version="1.0.0")

BASE_DIR = Path(__file__).parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

# ── Config ──────────────────────────────────────────────────────────────────
MODEL = "gemma4:latest"        # swap to gemma4:2b for edge / low-RAM devices
STREAM = True


# ── Request schema ───────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str
    mode: str = "general"        # general | triage | resources | sitrep | comms
    history: list[dict] = []


class TriageRequest(BaseModel):
    casualties: int
    critical: int
    walking_wounded: int
    location: str
    resources_available: str


# ── Routes ───────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/chat")
async def chat(body: ChatRequest):
    """
    Streaming chat endpoint. Returns newline-delimited JSON chunks
    so the frontend can render tokens in real-time.
    """
    system_prompt = SYSTEM_PROMPTS.get(body.mode, SYSTEM_PROMPTS["general"])

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(body.history)
    messages.append({"role": "user", "content": body.message})

    def generate():
        stream = ollama.chat(
            model=MODEL,
            messages=messages,
            stream=True,
        )
        for chunk in stream:
            token = chunk["message"]["content"]
            yield json.dumps({"token": token}) + "\n"

    return StreamingResponse(generate(), media_type="application/x-ndjson")


@app.post("/api/triage")
async def triage(body: TriageRequest):
    """
    Structured triage report generator.
    Takes raw numbers and returns a prioritised action plan.
    """
    prompt = f"""
You are a field triage coordinator. Generate a structured START triage action plan.

Situation:
- Location: {body.location}
- Total casualties: {body.casualties}
- Critical (immediate): {body.critical}
- Walking wounded (minor): {body.walking_wounded}
- Delayed (others): {body.casualties - body.critical - body.walking_wounded}
- Available resources: {body.resources_available}

Provide:
1. Immediate priority actions (first 10 minutes)
2. Resource allocation plan
3. Evacuation priority order
4. Communication checklist for command

Use concise, field-ready language. No fluff.
"""
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPTS["triage"]},
            {"role": "user", "content": prompt},
        ],
    )
    return {"report": response["message"]["content"]}


@app.post("/api/sitrep")
async def generate_sitrep(request: Request):
    """
    Generate a SALUTE-format situation report from free-form notes.
    """
    data = await request.json()
    notes = data.get("notes", "")

    prompt = f"""
Convert the following field notes into a formal SALUTE situation report (Size, Activity, Location, Unit, Time, Equipment).
Also append a brief BLUF (Bottom Line Up Front) at the top.

Field notes:
{notes}

Format the output clearly with section headers.
"""
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPTS["sitrep"]},
            {"role": "user", "content": prompt},
        ],
    )
    return {"sitrep": response["message"]["content"]}


@app.get("/api/health")
async def health():
    """Check Ollama + model availability."""
    try:
        models = ollama.list()
        raw = models.get("models", []) if isinstance(models, dict) else (models.models if hasattr(models, "models") else [])
        model_names = [m.model if hasattr(m, "model") else m["name"] for m in raw]
        available = any(MODEL.split(":")[0] in name for name in model_names)
        return {
            "status": "ok",
            "model": MODEL,
            "model_available": available,
            "all_models": model_names,
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
