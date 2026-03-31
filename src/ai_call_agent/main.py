import os
import base64
import json
import uuid
import logging

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from telnyx import Telnyx

# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
load_dotenv()

TELNYX_API_KEY = os.environ["TELNYX_API_KEY"]
QUESTION1_URL = os.environ["QUESTION1_URL"]
QUESTION2_URL = os.environ["QUESTION2_URL"]

client = Telnyx(api_key=TELNYX_API_KEY)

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
# Telnyx command helpers (with unified error handling)
# ---------------------------------------------------------------------------

def _safe_hangup(ccid: str) -> None:
    """Issue a hangup, swallowing all errors."""
    try:
        client.calls.hangup(
            call_control_id=ccid,
            command_id=str(uuid.uuid4()),
        )
    except Exception as exc:
        logger.error(f"Hangup error: {exc}")


def _safe_playback_start(ccid: str, audio_url: str, next_stage: str) -> None:
    try:
        client.calls.playback_start(
            call_control_id=ccid,
            audio_url=audio_url,
            client_state=encode_state(next_stage),
            command_id=str(uuid.uuid4()),
        )
    except Exception as e:
        err_str = str(e)
        if "404" in err_str:
            logger.warning(f"Command 404 (call ended): {err_str}")
        elif "422" in err_str:
            logger.error(f"Command 422 (invalid): {err_str}")
            _safe_hangup(ccid)
        else:
            logger.error(f"Command error: {err_str}")


def _safe_record_start(ccid: str, next_stage: str) -> None:
    try:
        client.calls.record_start(
            call_control_id=ccid,
            format="mp3",
            channels="single",
            record_max_length=10,
            client_state=encode_state(next_stage),
            command_id=str(uuid.uuid4()),
        )
    except Exception as e:
        err_str = str(e)
        if "404" in err_str:
            logger.warning(f"Command 404 (call ended): {err_str}")
        elif "422" in err_str:
            logger.error(f"Command 422 (invalid): {err_str}")
            _safe_hangup(ccid)
        else:
            logger.error(f"Command error: {err_str}")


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
        _safe_playback_start(ccid, QUESTION1_URL, "Q1_PLAYING")

    elif event_type == "call.playback.ended":
        if stage == "Q1_PLAYING":
            _safe_record_start(ccid, "Q1_RECORDING")
        elif stage == "Q2_PLAYING":
            _safe_record_start(ccid, "Q2_RECORDING")
        else:
            logger.info(f"call.playback.ended in unexpected stage: {stage!r}")

    elif event_type == "call.recording.saved":
        if stage == "Q1_RECORDING":
            logger.info(f"Q1 recording saved. recording_id: {payload.get('recording_id')}")
            _safe_playback_start(ccid, QUESTION2_URL, "Q2_PLAYING")
        elif stage == "Q2_RECORDING":
            logger.info(f"Q2 recording saved. recording_id: {payload.get('recording_id')}")
            _safe_hangup(ccid)
        else:
            logger.info(f"call.recording.saved in unexpected stage: {stage!r}")

    elif event_type == "call.hangup":
        logger.info(f"Call ended. hangup_cause={payload.get('hangup_cause')} stage={stage}")

    else:
        logger.info(f"Unhandled event: {event_type}")

    return JSONResponse({"status": "ok"})
