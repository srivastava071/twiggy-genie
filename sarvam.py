"""Server-only Sarvam integration. Keys never enter the browser."""

import json, os, re, time
from collections import deque
from pathlib import Path
import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from commerce import D

router = APIRouter(prefix="/api/sarvam")
calls = deque()
DISH_NAMES = sorted({d["name"].split(" (")[0] for d in D.values()})
usage = dict(calls=0, input=0, output=0)


def cost():
    """Rupees at the listed sarvam-105b rates, ignoring cheaper cached input."""
    return (usage["input"] * 29.28 + usage["output"] * 73.2) / 1e6


def key():
    if os.getenv("FAST_EVAL"):
        return ""
    path = Path(__file__).with_name(".env")
    value = os.getenv("SARVAM_API_KEY", "").strip()
    if not value and path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("SARVAM_API_KEY="):
                value = line.partition("=")[2].strip()
    return value


async def invoke(endpoint, **body):
    secret = key()
    if not secret:
        raise HTTPException(503, "Sarvam is not configured.")
    now = time.monotonic()
    while calls and now - calls[0] > 86400:
        calls.popleft()
    if len(calls) >= int(os.getenv("SARVAM_DAILY_CALLS", "100")) or sum(
        now - t < 60 for t in calls
    ) >= int(os.getenv("SARVAM_MINUTE_CALLS", "30")):
        raise HTTPException(429, "Sarvam request limit reached. Use local mode.")
    calls.append(now)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                "https://api.sarvam.ai/" + endpoint,
                headers={"api-subscription-key": secret},
                **body
            )
            response.raise_for_status()
            data = response.json()
            spent = data.get("usage") or {}
            usage["calls"] += 1
            usage["input"] += spent.get("prompt_tokens") or 0
            usage["output"] += spent.get("completion_tokens") or 0
            return data
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Sarvam unavailable. Check credentials, credits and connectivity."
        ) from None


@router.get("/status")
def status():
    return {"configured": bool(key())}


@router.post("/listen")
async def listen(request: Request):
    mime = request.headers.get("content-type", "").partition(";")[0]
    extensions = {
        "audio/webm": "webm",
        "audio/mp4": "mp4",
        "audio/ogg": "ogg",
        "audio/wav": "wav",
    }
    if mime not in extensions:
        raise HTTPException(415, "Unsupported recording format")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 3000000:
            raise HTTPException(413, "Record a shorter request.")
        data.extend(chunk)
    if not data:
        raise HTTPException(400, "Empty recording")
    result = await invoke(
        "speech-to-text",
        files={"file": ("request." + extensions[mime], bytes(data), mime)},
        # Keep the speaker's own words in Roman script. Translation changed short
        # replies: "haan, order kar do" came back as a question.
        data={
            "model": "saaras:v4",
            "mode": "translit",
            "keyterms": json.dumps(DISH_NAMES[:50]),
        },
    )
    text = result.get("transcript", "").strip()
    if not text or len(text) > 500:
        raise HTTPException(422, "Please try a shorter, clearer request.")
    return {"text": text}


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=700)


@router.post("/speak")
async def speak(body: Speech):
    result = await invoke(
        "text-to-speech",
        json={
            "text": body.text,
            "model": "bulbul:v3",
            "speaker": "shubh",
            "target_language_code": (
                "hi-IN" if re.search(r"[\u0900-\u097f]", body.text) else "en-IN"
            ),
            "output_audio_codec": "wav",
        },
    )
    if not result.get("audios"):
        raise HTTPException(502, "Speech unavailable.")
    return {"audio": result["audios"][0]}
