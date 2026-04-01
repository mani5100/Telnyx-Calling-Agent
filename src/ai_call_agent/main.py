import asyncio
import os
import base64
import json
import uuid
import logging

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
load_dotenv()

TELNYX_API_KEY = os.environ["TELNYX_API_KEY"]
QUESTION1_URL = os.environ["QUESTION1_URL"]
QUESTION2_URL = os.environ["QUESTION2_URL"]

TELNYX_BASE = "https://api.telnyx.com/v2"
RECORD_DURATION = 5  # seconds per answer recording

# Tracks which (call_control_id, stage) pairs have received a final transcript
_transcript_received: dict[str, set[str]] = {}
# Tracks the active recording stage per call for labeling transcription events
_call_stage: dict[str, str] = {}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def encode_state(stage: str) -> str:
    """Encode {"stage": stage} as base64-encoded JSON."""
    return base64.b64encode(json.dumps({"stage": stage}).encode()).decode()


def decode_state(client_state_b64: str | None) -> dict:
    """Decode a base64-encoded JSON state string. Never raises."""
    if not client_state_b64:
        return {}
    try:
        return json.loads(base64.b64decode(client_state_b64).decode())
    except Exception as exc:
        logger.warning(f"Failed to decode client_state: {exc}")
        return {}


# ---------------------------------------------------------------------------
# Telnyx REST helpers (direct httpx — SDK 4.88.1 does not expose action methods)
# ---------------------------------------------------------------------------

def _telnyx_post(ccid: str, action: str, body: dict) -> httpx.Response:
    url = f"{TELNYX_BASE}/calls/{ccid}/actions/{action}"
    headers = {
        "Authorization": f"Bearer {TELNYX_API_KEY}",
        "Content-Type": "application/json",
    }
    return httpx.post(url, json=body, headers=headers, timeout=10)


def _safe_hangup(ccid: str) -> None:
    try:
        resp = _telnyx_post(ccid, "hangup", {"command_id": str(uuid.uuid4())})
        if resp.status_code not in (200, 201):
            logger.error(f"Hangup error {resp.status_code}: {resp.text}")
    except Exception as exc:
        logger.error(f"Hangup error: {exc}")


def _safe_playback_start(ccid: str, audio_url: str, next_stage: str) -> None:
    try:
        body = {
            "audio_url": audio_url,
            "client_state": encode_state(next_stage),
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "playback_start", body)
        if resp.status_code == 404:
            logger.warning("playback_start 404 — call already ended")
        elif resp.status_code == 422:
            if "90018" in resp.text or "already ended" in resp.text:
                logger.info("playback_start skipped — call already ended (post-hangup event)")
            else:
                logger.error(f"playback_start 422: {resp.text}")
                _safe_hangup(ccid)
        elif resp.status_code not in (200, 201):
            logger.error(f"playback_start error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"playback_start OK → stage={next_stage}")
    except Exception as exc:
        logger.error(f"playback_start error: {exc}")


def _safe_record_start(ccid: str, next_stage: str) -> None:
    try:
        body = {
            "format": "mp3",
            "channels": "single",
            "client_state": encode_state(next_stage),
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "record_start", body)
        if resp.status_code == 404:
            logger.warning("record_start 404 — call already ended")
        elif resp.status_code == 422:
            logger.error(f"record_start 422: {resp.text}")
            _safe_hangup(ccid)
        elif resp.status_code not in (200, 201):
            logger.error(f"record_start error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"record_start OK → stage={next_stage}")
    except Exception as exc:
        logger.error(f"record_start error: {exc}")


def _safe_transcription_start(ccid: str, next_stage: str) -> None:
    try:
        body = {
            "transcription_engine": "Deepgram",
            "transcription_tracks": "inbound",
            "language": "en-US",
            "client_state": encode_state(next_stage),
            "command_id": str(uuid.uuid4()),
        }
        resp = _telnyx_post(ccid, "transcription_start", body)
        if resp.status_code == 404:
            logger.warning("transcription_start 404 — call already ended")
        elif resp.status_code == 422:
            logger.error(f"transcription_start 422: {resp.text}")
        elif resp.status_code not in (200, 201):
            logger.error(f"transcription_start error {resp.status_code}: {resp.text}")
        else:
            logger.info(f"transcription_start OK → stage={next_stage}")
    except Exception as exc:
        logger.error(f"transcription_start error: {exc}")


def _safe_transcription_stop(ccid: str) -> None:
    try:
        resp = _telnyx_post(ccid, "transcription_stop", {"command_id": str(uuid.uuid4())})
        if resp.status_code == 404:
            logger.info("transcription_stop 404 — call already ended, skipping")
        elif resp.status_code not in (200, 201):
            logger.error(f"transcription_stop error {resp.status_code}: {resp.text}")
        else:
            logger.info("transcription_stop OK")
    except Exception as exc:
        logger.error(f"transcription_stop error: {exc}")


async def _delayed_hangup(ccid: str) -> None:
    """Wait briefly after Q2 recording saved so Deepgram can deliver the
    final transcription event before the call is torn down."""
    await asyncio.sleep(2)
    _safe_hangup(ccid)


async def _delayed_record_stop(ccid: str) -> None:
    """Wait RECORD_DURATION seconds then explicitly stop recording so
    call.recording.saved fires mid-call and the flow continues."""
    await asyncio.sleep(RECORD_DURATION)
    try:
        resp = _telnyx_post(ccid, "record_stop", {"command_id": str(uuid.uuid4())})
        if resp.status_code == 404:
            logger.info("record_stop 404 — call already ended, skipping")
        elif resp.status_code not in (200, 201):
            logger.error(f"record_stop error {resp.status_code}: {resp.text}")
        else:
            logger.info("record_stop OK — waiting for call.recording.saved")
    except Exception as exc:
        logger.error(f"record_stop error: {exc}")


# ---------------------------------------------------------------------------
# Webhook endpoint
# ---------------------------------------------------------------------------

@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    event_type = body.get("data", {}).get("event_type", "")
    payload = body.get("data", {}).get("payload", {})
    ccid = payload.get("call_control_id")
    state = decode_state(payload.get("client_state"))
    stage = state.get("stage", "")

    if event_type == "call.initiated":
        logger.info("call.initiated received")

    elif event_type == "call.answered":
        _safe_transcription_start(ccid, "TRANSCRIBING")
        _safe_playback_start(ccid, QUESTION1_URL, "Q1_PLAYING")

    elif event_type == "call.playback.ended":
        if stage == "Q1_PLAYING":
            _call_stage[ccid] = "Q1_RECORDING"
            _safe_record_start(ccid, "Q1_RECORDING")
            asyncio.create_task(_delayed_record_stop(ccid))
        elif stage == "Q2_PLAYING":
            _call_stage[ccid] = "Q2_RECORDING"
            _safe_record_start(ccid, "Q2_RECORDING")
            asyncio.create_task(_delayed_record_stop(ccid))
        else:
            logger.info(f"call.playback.ended in unexpected stage: {stage!r}")

    elif event_type == "call.recording.saved":
        if stage == "Q1_RECORDING":
            logger.info(f"Q1 recording saved. recording_id: {payload.get('recording_id')}")
            _safe_playback_start(ccid, QUESTION2_URL, "Q2_PLAYING")
        elif stage == "Q2_RECORDING":
            logger.info(f"Q2 recording saved. recording_id: {payload.get('recording_id')}")
            asyncio.create_task(_delayed_hangup(ccid))
        else:
            logger.info(f"call.recording.saved in unexpected stage: {stage!r}")

    elif event_type == "call.transcription":
        transcript = payload.get("transcription_data", {}).get("transcript", "")
        is_final = payload.get("transcription_data", {}).get("is_final", False)
        if not is_final:
            return JSONResponse({"status": "ok"})
        active_stage = _call_stage.get(ccid, "")
        if active_stage == "Q1_RECORDING":
            label = "Q1"
        elif active_stage == "Q2_RECORDING":
            label = "Q2"
        else:
            logger.warning(f"call.transcription outside recording window: active_stage={active_stage!r}, transcript: {transcript!r}")
            return JSONResponse({"status": "ok"})
        logger.info(f"TRANSCRIPT [{label}] ccid={ccid} | {transcript}")
        _transcript_received.setdefault(ccid, set()).add(active_stage)

    elif event_type == "call.hangup":
        logger.info(f"Call ended. hangup_cause={payload.get('hangup_cause')} stage={stage}")
        _call_stage.pop(ccid, None)
        received = _transcript_received.pop(ccid, set())
        if "Q1_RECORDING" not in received:
            logger.warning(f"TRANSCRIPT MISSING [Q1] ccid={ccid} — no is_final received for Q1 window")
        if "Q2_RECORDING" not in received:
            logger.warning(f"TRANSCRIPT MISSING [Q2] ccid={ccid} — no is_final received for Q2 window")

    else:
        logger.info(f"Unhandled event: {event_type}")

    return JSONResponse({"status": "ok"})
